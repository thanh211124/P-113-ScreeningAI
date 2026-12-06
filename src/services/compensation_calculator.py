"""Monthly VND estimates for standard resident employees; all arithmetic uses Decimal."""

from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from src.schemas.interview import CompensationInput
from src.services.interview_errors import InterviewError

D = Decimal
REGION_MINIMUM = {1: D("5310000"), 2: D("4730000"), 3: D("4140000"), 4: D("3700000")}
BRACKETS = [(D("10000000"), D("0.05")), (D("30000000"), D("0.10")),
            (D("60000000"), D("0.20")), (D("100000000"), D("0.30")), (None, D("0.35"))]
SOURCES = [
    "https://chinhphu.vn/?classid=1&docid=216495&orggroupid=1&pageid=27160",
    "https://xaydungchinhsach.chinhphu.vn/chi-tiet-bieu-thue-thu-nhap-ca-nhan-luy-tien-tung-phan-119260327091407544.htm",
    "https://xaydungchinhsach.chinhphu.vn/nghi-quyet-110-2025-ubtvqh15-dieu-chinh-muc-giam-tru-gia-canh-cua-thue-thu-nhap-ca-nhan-119251110101313787.htm",
    "https://xaydungchinhsach.chinhphu.vn/toan-van-luat-so-41-2024-qh15-bao-hiem-xa-hoi-119240723163650489.htm",
    "https://xaydungchinhsach.chinhphu.vn/toan-van-luat-viec-lam-119250711173403835.htm",
    "https://baohiemxahoi.gov.vn/tintuc/Pages/cai-cach-thu-tuc-hanh-chinh.aspx?CateID=0&ItemID=25677",
    "https://phapluat.gov.vn/tin-tuc/ba-nhom-doi-tuong-dong-bao-hiem-xa-hoi-bao-hiem-y-te-bao-hiem-that-nghiep-theo-luong-co-so-moi",
    "https://baohiemxahoi.gov.vn/chidaodieuhanh/pages/thong-tin-bao-chi.aspx?CateID=0&ItemID=27087&OtItem=date",
    "https://chinhphu.vn/?docid=216493&pageid=27160",
]


def money(value: Decimal) -> str:
    return str(value.quantize(D("1"), rounding=ROUND_HALF_UP))


def policy_for(day: date) -> dict:
    if day.year != 2026:
        raise InterviewError(422, "COMPENSATION_POLICY_UNAVAILABLE", "Chưa có policy đã xác minh cho ngày yêu cầu.")
    reference = D("2340000") if day < date(2026, 7, 1) else D("2530000")
    return {"id": "vn-resident-2026", "version": "2026-h1" if day.month < 7 else "2026-h2",
            "effectiveFrom": "2026-01-01" if day.month < 7 else "2026-07-01",
            "effectiveUntil": "2026-06-30" if day.month < 7 else "2026-12-31",
            "personalDeduction": "15500000", "dependentDeduction": "6200000", "insuranceCap": money(reference * 20),
            "regionMinimums": {str(k): money(v) for k, v in REGION_MINIMUM.items()},
            "employeeRates": {"social": "0.08", "health": "0.015", "unemployment": "0.01"},
            "employerRates": {"social": "0.175", "health": "0.03", "unemployment": "0.01"},
            "taxBrackets": [{"upper": money(upper) if upper else None, "rate": str(rate)} for upper, rate in BRACKETS],
            "sources": SOURCES, "verifiedOn": "2026-11-22", "rounding": "ROUND_HALF_UP to 1 VND per component",
            "requiredFields": ["amount", "insuranceSalary", "region", "dependents", "calculationDate"],
            "scope": "VND/month; resident standard employment contract; no exempt allowances or special insurance rates"}


def progressive_tax(taxable: Decimal) -> tuple[Decimal, list[dict]]:
    lower = D(0)
    tax = D(0)
    trace = []
    for upper, rate in BRACKETS:
        base = max(D(0), taxable - lower) if upper is None else max(D(0), min(taxable, upper) - lower)
        subtotal = base * rate
        tax += subtotal
        trace.append({"base": money(base), "rate": str(rate), "tax": money(subtotal)})
        if upper is not None:
            lower = upper
    return D(money(tax)), trace


def _forward(gross: Decimal, data: CompensationInput, policy: dict) -> dict:
    base = min(data.insurance_salary, D(policy["insuranceCap"]))
    ui_base = min(data.insurance_salary, REGION_MINIMUM[data.region] * 20)
    employee = {"social": D(money(base * D("0.08"))), "health": D(money(base * D("0.015"))),
                "unemployment": D(money(ui_base * D("0.01")))}
    employer = {"social": D(money(base * D("0.175"))), "health": D(money(base * D("0.03"))),
                "unemployment": D(money(ui_base * D("0.01")))}
    insurance = sum(employee.values(), D(0))
    deduction = D(policy["personalDeduction"]) + D(policy["dependentDeduction"]) * data.dependents
    taxable = max(D(0), gross - insurance - deduction)
    pit, brackets = progressive_tax(taxable)
    return {"gross": money(gross), "net": money(gross - insurance - pit),
            "employeeInsurance": {**{k: money(v) for k, v in employee.items()}, "total": money(insurance)},
            "employerInsurance": {**{k: money(v) for k, v in employer.items()}, "total": money(sum(employer.values(), D(0)))},
            "taxableIncomeBeforeDeductions": money(gross), "deductions": money(deduction), "taxableIncome": money(taxable),
            "pit": money(pit), "employerTotalCost": money(gross + sum(employer.values(), D(0))), "trace": brackets}


def calculate_compensation(data: CompensationInput, *, budget_min=None, budget_max=None, budget_currency="VND") -> dict:
    policy = policy_for(data.calculation_date)
    if data.policy_id != policy["id"]:
        raise InterviewError(422, "COMPENSATION_POLICY_UNAVAILABLE", "Policy không tồn tại hoặc không có hiệu lực.")
    if data.insurance_salary < REGION_MINIMUM[data.region]:
        raise InterviewError(422, "COMPENSATION_INPUT_INVALID", "Lương đóng bảo hiểm thấp hơn mức tối thiểu vùng trong phạm vi hỗ trợ.")
    gross = data.amount
    if data.direction == "net_to_gross":
        low, high = D(0), D("1000000000000")
        for _ in range(64):
            mid = ((low + high) / 2).quantize(D(1), rounding=ROUND_HALF_UP)
            result = _forward(mid, data, policy)
            residual = D(result["net"]) - data.amount
            gross = mid
            if abs(residual) <= 1:
                break
            if residual < 0:
                low = mid + 1
            else:
                high = mid - 1
        else:
            raise InterviewError(422, "COMPENSATION_NON_CONVERGENCE", "Không tìm được Gross trong sai số 1 VND.")
    if gross < data.insurance_salary:
        raise InterviewError(422, "COMPENSATION_INPUT_INVALID", "Gross không được thấp hơn lương đóng bảo hiểm trong phạm vi hỗ trợ.")
    result = _forward(gross, data, policy)
    status, delta = "unknown", None
    if budget_currency != "VND":
        status = "currency_mismatch"
    elif budget_max is not None:
        delta = money(gross - D(str(budget_max)))
        status = "over" if gross > D(str(budget_max)) else ("below" if budget_min is not None and gross < D(str(budget_min)) else "within")
    result.update({"budgetStatus": status, "budgetDelta": delta, "policy": policy,
                   "input": data.model_dump(mode="json", by_alias=True),
                   "residual": money(D(result["net"]) - data.amount) if data.direction == "net_to_gross" else "0",
                   "assumptions": ["Ước tính lương tháng, không bao gồm miễn giảm đặc thù, thưởng và thu nhập ngoài hợp đồng."]})
    return result
