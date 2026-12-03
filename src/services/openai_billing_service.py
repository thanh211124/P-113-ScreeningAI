"""OpenAI Organization Costs & Usage API Client (`sk-admin-...`) với lọc theo đúng API Key dự án.

Đồng bộ trực tiếp hóa đơn thực tế từ OpenAI Platform:
- Tự động dò `api_key_id` (`key_...`) tương ứng với `OPENAI_API_KEY` đang cấu hình của dự án P-113
  qua `GET /v1/organization/projects` + `GET /v1/organization/projects/{id}/api_keys` (so khớp
  prefix + 4 ký tự cuối của `redacted_value` dạng `sk-proj-****tTsA`), loại bỏ hoàn toàn chi phí của
  các key khác trong cùng `Default project` (như Lab10, Lab07...).
- Truyền `api_key_ids[]=key_...` vào cả 3 API:
  1. `GET /v1/organization/costs`
  2. `GET /v1/organization/usage/completions`
  3. `GET /v1/organization/usage/embeddings`
"""

from __future__ import annotations

import logging
import re
import time
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

from src.config import get_settings
from src.services.ai_usage_service import estimate_ai_cost, normalize_model_name

logger = logging.getLogger(__name__)

OPENAI_ORG_API_BASE = "https://api.openai.com/v1/organization"
_CACHE_TTL_SECONDS = 60.0
_KEY_LIST_CACHE_TTL_SECONDS = 300.0

_RUNTIME_ADMIN_KEY_OVERRIDE: str = ""
_RUNTIME_PROJECT_ID_OVERRIDE: str = ""
_RUNTIME_API_KEY_ID_OVERRIDE: str = ""
_BILLING_CACHE: dict[tuple[int, str], tuple[float, OpenAIBillingSnapshot]] = {}
_KEYS_CACHE: dict[str, tuple[float, list[OpenAIProjectKeyItem]]] = {}


@dataclass
class OpenAIProjectKeyItem:
    key_id: str
    name: str
    redacted_value: str
    project_id: str
    project_name: str
    matches_app_key: bool = False


@dataclass
class OpenAIBillingSnapshot:
    configured: bool = False
    synced: bool = False
    error_message: str | None = None
    key_hint: str | None = None
    tracked_api_key_id: str | None = None
    tracked_api_key_name: str | None = None
    total_cost_usd: float = 0.0
    current_month_cost_usd: float = 0.0
    all_time_cost_usd: float = 0.0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cached_tokens: int = 0
    total_tokens: int = 0
    total_calls: int = 0
    daily_map: dict[str, dict[str, Any]] = field(default_factory=dict)
    model_map: dict[str, dict[str, Any]] = field(default_factory=dict)


def get_effective_admin_key() -> tuple[str, str, str]:
    settings = get_settings()
    key = (_RUNTIME_ADMIN_KEY_OVERRIDE or settings.openai_admin_api_key or "").strip()
    proj = (_RUNTIME_PROJECT_ID_OVERRIDE or settings.openai_org_project_id or "").strip()
    api_key_id = (_RUNTIME_API_KEY_ID_OVERRIDE or settings.openai_org_api_key_id or "auto").strip()
    return key, proj, api_key_id


def set_runtime_openai_admin_key(
    admin_api_key: str,
    project_id: str = "",
    api_key_id: str = "auto",
) -> None:
    global _RUNTIME_ADMIN_KEY_OVERRIDE, _RUNTIME_PROJECT_ID_OVERRIDE, _RUNTIME_API_KEY_ID_OVERRIDE
    _RUNTIME_ADMIN_KEY_OVERRIDE = admin_api_key.strip()
    _RUNTIME_PROJECT_ID_OVERRIDE = project_id.strip()
    _RUNTIME_API_KEY_ID_OVERRIDE = (api_key_id or "auto").strip()
    _BILLING_CACHE.clear()
    _KEYS_CACHE.clear()


def mask_api_key(key: str) -> str | None:
    if not key:
        return None
    if len(key) <= 12:
        return key[:4] + "..."
    return f"{key[:9]}...{key[-4:]}"


def matches_redacted_key(full_secret: str, redacted_value: str) -> bool:
    """So khớp `OPENAI_API_KEY` đầy đủ với chuỗi ẩn danh `sk-proj-****tTsA` của OpenAI."""
    secret = (full_secret or "").strip()
    redacted = (redacted_value or "").strip()
    if not secret or not redacted:
        return False
    parts = re.split(r"\*+|\.\.\.", redacted)
    if len(parts) < 2:
        return False
    prefix, suffix = parts[0], parts[-1]
    if not suffix or len(suffix) < 3:
        return False
    return secret.startswith(prefix) and secret.endswith(suffix)


async def list_organization_api_keys(
    *,
    force_refresh: bool = False,
) -> list[OpenAIProjectKeyItem]:
    """Liệt kê toàn bộ Project API Keys trong tài khoản OpenAI và đánh dấu key đang dùng cho P-113."""
    settings = get_settings()
    if settings.app_env == "test":
        return []

    admin_key, project_filter, _ = get_effective_admin_key()
    if not admin_key or admin_key.startswith("your-"):
        return []

    cache_id = f"{admin_key[:12]}:{project_filter}:{settings.openai_api_key[-4:] if settings.openai_api_key else ''}"
    now_mono = time.monotonic()
    if not force_refresh and cache_id in _KEYS_CACHE:
        ts, cached_items = _KEYS_CACHE[cache_id]
        if now_mono - ts < _KEY_LIST_CACHE_TTL_SECONDS:
            return cached_items

    headers = {"Authorization": f"Bearer {admin_key}"}
    discovered: list[OpenAIProjectKeyItem] = []

    try:
        async with httpx.AsyncClient(headers=headers, timeout=15.0) as client:
            proj_resp = await client.get(
                f"{OPENAI_ORG_API_BASE}/projects",
                params={"limit": 100},
            )
            if proj_resp.status_code != 200:
                return []
            projects = proj_resp.json().get("data") or []
            for proj in projects:
                pid = str(proj.get("id") or "")
                pname = str(proj.get("name") or pid)
                if not pid:
                    continue
                if project_filter and pid != project_filter:
                    continue

                keys_resp = await client.get(
                    f"{OPENAI_ORG_API_BASE}/projects/{pid}/api_keys",
                    params={"limit": 100},
                )
                if keys_resp.status_code != 200:
                    continue
                for k in keys_resp.json().get("data") or []:
                    kid = str(k.get("id") or "")
                    if not kid:
                        continue
                    raw_name = k.get("name")
                    redacted = str(k.get("redacted_value") or "")
                    short_redacted = re.sub(r"\*{4,}", "...", redacted)
                    is_match = matches_redacted_key(settings.openai_api_key, redacted)
                    discovered.append(
                        OpenAIProjectKeyItem(
                            key_id=kid,
                            name=str(raw_name) if raw_name else "Unnamed Key",
                            redacted_value=short_redacted,
                            project_id=pid,
                            project_name=pname,
                            matches_app_key=is_match,
                        )
                    )
    except Exception as exc:  # noqa: BLE001
        logger.debug("OpenAI project API key discovery failed: %s", exc)
        return []

    # Đưa key khớp P-113 lên đầu danh sách
    discovered.sort(key=lambda item: (not item.matches_app_key, item.name.lower()))
    _KEYS_CACHE[cache_id] = (now_mono, discovered)
    return discovered


async def resolve_target_api_key(
    configured_api_key_id: str,
) -> tuple[str | None, str | None]:
    """Xác định `(api_key_id, label)` cần lọc:
    - `'all'`: không lọc theo key (lấy cả tài khoản / project).
    - `'key_...'`: lọc đúng ID được chỉ định.
    - `'auto'` / rỗng: tự tìm key khớp `OPENAI_API_KEY` (hoặc tên `'P-113'`).
    """
    mode = (configured_api_key_id or "auto").strip()
    if mode.lower() == "all":
        return None, "Tất cả API Keys"

    keys = await list_organization_api_keys()
    if mode and mode.lower() != "auto":
        for item in keys:
            if item.key_id == mode:
                return item.key_id, f"{item.name} ({item.redacted_value})"
        return mode, mode

    # Auto-detect theo đuôi của OPENAI_API_KEY trong .env
    for item in keys:
        if item.matches_app_key:
            return item.key_id, f"{item.name} ({item.redacted_value})"

    # Fallback theo tên key 'P-113' nếu có
    for item in keys:
        if "113" in item.name.lower():
            return item.key_id, f"{item.name} ({item.redacted_value})"

    return None, None


async def _fetch_paginated_buckets(
    client: httpx.AsyncClient,
    url: str,
    base_params: list[tuple[str, str | int]],
    max_pages: int = 12,
) -> list[dict[str, Any]]:
    buckets: list[dict[str, Any]] = []
    next_page: str | None = None

    for _ in range(max_pages):
        params = list(base_params)
        if next_page:
            params.append(("page", next_page))
        resp = await client.get(url, params=params)
        if resp.status_code != 200:
            body_msg = ""
            try:
                err_json = resp.json()
                body_msg = str((err_json.get("error") or {}).get("message") or "")
            except Exception:  # noqa: BLE001
                body_msg = resp.text[:200]
            if resp.status_code in (401, 403):
                raise PermissionError(
                    body_msg
                    or "Key không có quyền đọc Organization Costs. Hãy dùng Admin Key bắt đầu bằng 'sk-admin-...'."
                )
            raise RuntimeError(f"OpenAI Billing API trả mã {resp.status_code}: {body_msg}")

        payload = resp.json()
        data = payload.get("data") or []
        if isinstance(data, list):
            buckets.extend(data)
        if not payload.get("has_more") or not payload.get("next_page"):
            break
        next_page = str(payload["next_page"])

    return buckets


def _extract_model_from_line_item(line_item: str | None) -> str:
    if not line_item:
        return "other"
    first_part = line_item.split(",")[0].strip()
    return normalize_model_name(first_part)


async def fetch_openai_billing_snapshot(
    *,
    days: int = 30,
    force_refresh: bool = False,
) -> OpenAIBillingSnapshot:
    """Truy vấn trực tiếp hóa đơn USD & token từ OpenAI Organization API (lọc đúng API key của P-113)."""
    settings = get_settings()
    if settings.app_env == "test":
        return OpenAIBillingSnapshot(configured=False, synced=False)

    admin_key, project_id, api_key_pref = get_effective_admin_key()
    if not admin_key or admin_key.startswith("your-"):
        return OpenAIBillingSnapshot(configured=False, synced=False)

    target_key_id, target_key_label = await resolve_target_api_key(api_key_pref)

    cache_key = (days, f"{admin_key[:12]}:{project_id}:{target_key_id or 'all'}")
    now_mono = time.monotonic()
    if not force_refresh and cache_key in _BILLING_CACHE:
        ts, cached_snap = _BILLING_CACHE[cache_key]
        if now_mono - ts < _CACHE_TTL_SECONDS:
            return cached_snap

    now_dt = datetime.now(UTC)
    today_midnight = datetime(now_dt.year, now_dt.month, now_dt.day, tzinfo=UTC)
    month_start = int(datetime(now_dt.year, now_dt.month, 1, tzinfo=UTC).timestamp())
    start_window = int((today_midnight - timedelta(days=max(1, days) - 1)).timestamp())
    start_all_time = int((today_midnight - timedelta(days=180)).timestamp())

    headers = {"Authorization": f"Bearer {admin_key}"}
    snap = OpenAIBillingSnapshot(
        configured=True,
        synced=False,
        key_hint=mask_api_key(admin_key),
        tracked_api_key_id=target_key_id,
        tracked_api_key_name=target_key_label,
    )

    try:
        async with httpx.AsyncClient(headers=headers, timeout=20.0) as client:
            cost_params: list[tuple[str, str | int]] = [
                ("start_time", start_all_time),
                ("bucket_width", "1d"),
                ("limit", 31),
                ("group_by[]", "line_item"),
            ]
            usage_params: list[tuple[str, str | int]] = [
                ("start_time", start_window),
                ("bucket_width", "1d"),
                ("limit", 31),
                ("group_by[]", "model"),
            ]
            if project_id:
                cost_params.append(("project_ids[]", project_id))
                usage_params.append(("project_ids[]", project_id))
            if target_key_id:
                cost_params.append(("api_key_ids[]", target_key_id))
                usage_params.append(("api_key_ids[]", target_key_id))

            cost_buckets = await _fetch_paginated_buckets(
                client, f"{OPENAI_ORG_API_BASE}/costs", cost_params, max_pages=10
            )
            comp_buckets = await _fetch_paginated_buckets(
                client, f"{OPENAI_ORG_API_BASE}/usage/completions", usage_params, max_pages=6
            )
            emb_buckets: list[dict[str, Any]] = []
            try:
                emb_buckets = await _fetch_paginated_buckets(
                    client, f"{OPENAI_ORG_API_BASE}/usage/embeddings", usage_params, max_pages=6
                )
            except Exception as emb_exc:  # noqa: BLE001
                logger.debug("OpenAI embeddings usage endpoint skipped: %s", emb_exc)

        daily_map: dict[str, dict[str, Any]] = defaultdict(
            lambda: {"cost": 0.0, "tokens": 0, "calls": 0}
        )
        model_map: dict[str, dict[str, Any]] = defaultdict(
            lambda: {"cost": 0.0, "prompt": 0, "completion": 0, "total": 0, "calls": 0}
        )

        all_time_cost = 0.0
        current_month_cost = 0.0
        window_cost = 0.0
        line_item_model_cost: dict[str, float] = defaultdict(float)

        for bucket in cost_buckets:
            b_start = int(bucket.get("start_time") or 0)
            day_key = datetime.fromtimestamp(b_start, tz=UTC).strftime("%Y-%m-%d")
            in_window = b_start >= start_window
            in_month = b_start >= month_start

            for res in bucket.get("results") or []:
                amt_obj = res.get("amount") or {}
                val = float(amt_obj.get("value") or 0.0)
                if val <= 0:
                    continue
                all_time_cost += val
                if in_month:
                    current_month_cost += val
                if in_window:
                    window_cost += val
                    daily_map[day_key]["cost"] += val
                    mdl_key = _extract_model_from_line_item(res.get("line_item"))
                    line_item_model_cost[mdl_key] += val

        prompt_tokens = 0
        completion_tokens = 0
        cached_tokens = 0
        total_calls = 0

        for bucket in [*comp_buckets, *emb_buckets]:
            b_start = int(bucket.get("start_time") or 0)
            if b_start < start_window:
                continue
            day_key = datetime.fromtimestamp(b_start, tz=UTC).strftime("%Y-%m-%d")
            for res in bucket.get("results") or []:
                raw_mdl = str(res.get("model") or "unknown")
                mdl = normalize_model_name(raw_mdl)
                in_tok = int(res.get("input_tokens") or 0)
                out_tok = int(res.get("output_tokens") or 0)
                c_tok = int(res.get("input_cached_tokens") or 0)
                reqs = int(res.get("num_model_requests") or 0)
                tot_tok = in_tok + out_tok

                if tot_tok <= 0 and reqs <= 0:
                    continue

                prompt_tokens += in_tok
                completion_tokens += out_tok
                cached_tokens += c_tok
                total_calls += reqs

                daily_map[day_key]["tokens"] += tot_tok
                daily_map[day_key]["calls"] += reqs

                model_map[mdl]["prompt"] += in_tok
                model_map[mdl]["completion"] += out_tok
                model_map[mdl]["total"] += tot_tok
                model_map[mdl]["calls"] += reqs
                model_map[mdl]["cost"] += estimate_ai_cost(
                    mdl, in_tok, out_tok, cached_tokens=c_tok
                )

        for mdl_key, billed_val in line_item_model_cost.items():
            if mdl_key in model_map and billed_val > 0:
                model_map[mdl_key]["cost"] = billed_val
            elif billed_val > 0 and mdl_key != "other":
                model_map[mdl_key]["cost"] += billed_val

        snap.synced = True
        snap.total_cost_usd = round(window_cost, 6)
        snap.current_month_cost_usd = round(current_month_cost, 6)
        snap.all_time_cost_usd = round(all_time_cost, 6)
        snap.prompt_tokens = prompt_tokens
        snap.completion_tokens = completion_tokens
        snap.cached_tokens = cached_tokens
        snap.total_tokens = prompt_tokens + completion_tokens
        snap.total_calls = total_calls
        snap.daily_map = dict(daily_map)
        snap.model_map = dict(model_map)

        _BILLING_CACHE[cache_key] = (now_mono, snap)
        return snap

    except Exception as exc:  # noqa: BLE001
        logger.warning("OpenAI Billing sync failed: %s", exc)
        snap.synced = False
        snap.error_message = str(exc)
        return snap
