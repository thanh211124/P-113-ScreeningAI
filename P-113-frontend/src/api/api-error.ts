import { AxiosError } from 'axios'
import type { ApiError, ApiErrorResponse } from '@/types/api'

interface FastApiValidationErrorItem {
  loc?: (string | number)[]
  msg?: string
  type?: string
}

export function normalizeError(error: unknown): ApiError {
  if (
    typeof error === 'object' &&
    error !== null &&
    'isApiError' in error &&
    (error as { isApiError?: boolean }).isApiError === true
  ) {
    const clientErr = error as {
      status?: number
      code?: string
      message?: string
      field?: string
      requestId?: string
    }
    const fieldErrors =
      clientErr.field && clientErr.message ? { [clientErr.field]: clientErr.message } : undefined
    return {
      status: clientErr.status ?? 422,
      code: clientErr.code ?? 'VALIDATION_ERROR',
      message: clientErr.message ?? 'Dữ liệu không hợp lệ.',
      field: clientErr.field,
      fieldErrors,
      requestId: clientErr.requestId,
    }
  }

  if (!(error instanceof AxiosError)) {
    return {
      status: 0,
      code: 'UNKNOWN',
      message: error instanceof Error ? error.message : 'Đã có lỗi xảy ra.',
    }
  }

  if (error.code === AxiosError.ECONNABORTED || error.code === AxiosError.ETIMEDOUT) {
    return { status: 0, code: 'TIMEOUT', message: 'Yêu cầu quá thời gian chờ. Vui lòng thử lại.' }
  }

  if (!error.response) {
    return {
      status: 0,
      code: 'NETWORK_ERROR',
      message: 'Không kết nối được tới máy chủ (FastAPI). Vui lòng kiểm tra backend đang chạy tại port 8000.',
    }
  }

  const { status, data, headers } = error.response
  const body = (data ?? {}) as ApiErrorResponse & { detail?: string | FastApiValidationErrorItem[] }

  let code = body.code || `HTTP_${status}`
  let message = body.message
  const field = body.field
  const headerRequestId = typeof headers?.['x-request-id'] === 'string' ? headers['x-request-id'] : undefined
  const requestId = body.request_id ?? body.requestId ?? headerRequestId
  let fields = body.fields ?? body.fieldErrors
  if (field && message && !fields) {
    fields = { [field]: message }
  }

  // Xử lý chuẩn định dạng lỗi từ FastAPI HTTPException (detail là string hoặc array)
  if (body.detail) {
    if (typeof body.detail === 'string') {
      code = body.detail
      switch (body.detail) {
        case 'INVALID_CREDENTIALS':
          message = 'Email hoặc mật khẩu không chính xác.'
          break
        case 'DUPLICATE_EMAIL':
          message = 'Email này đã được sử dụng. Vui lòng đăng nhập hoặc chọn email khác.'
          break
        case 'ACCOUNT_DISABLED':
          message = 'Tài khoản đã bị tạm khóa. Vui lòng liên hệ bộ phận hỗ trợ.'
          break
        case 'USER_NOT_FOUND':
          message = 'Không tìm thấy tài khoản người dùng.'
          break
        case 'FORBIDDEN_ROLE':
          message = 'Tài khoản không có quyền thực hiện hành động này.'
          break
        case 'MISSING_ACCESS_TOKEN':
        case 'EXPIRED_ACCESS_TOKEN':
        case 'INVALID_ACCESS_TOKEN':
        case 'MISSING_REFRESH_TOKEN':
        case 'INVALID_REFRESH_TOKEN':
          message = 'Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.'
          break
        default:
          message = body.detail
      }
    } else if (Array.isArray(body.detail)) {
      // Pydantic validation error (HTTP 422)
      code = 'VALIDATION_ERROR'
      fields = {}
      const msgs: string[] = []
      for (const item of body.detail) {
        const fieldName = Array.isArray(item.loc) && item.loc.length > 0
          ? String(item.loc[item.loc.length - 1])
          : 'field'
        const msg = item.msg || 'Không hợp lệ'
        fields[fieldName] = msg
        msgs.push(`${fieldName}: ${msg}`)
      }
      message = msgs.join('. ')
    }
  }

  if (!message) {
    if (fields && Object.keys(fields).length > 0) {
      message = Object.values(fields).join('. ')
    } else {
      message = defaultMessageFor(status)
    }
  }

  if (status >= 500 && requestId && !message.includes(requestId)) {
    message = `${message} (Mã tham chiếu: ${requestId})`
  }

  return {
    status,
    code,
    message,
    field,
    requestId,
    fieldErrors: fields,
  }
}

function defaultMessageFor(status: number): string {
  switch (status) {
    case 400:
      return 'Dữ liệu gửi lên không hợp lệ. Vui lòng kiểm tra lại các trường đã nhập.'
    case 401:
      return 'Phiên làm việc đã hết hạn hoặc chưa đăng nhập.'
    case 403:
      return 'Bạn không có quyền thực hiện thao tác này.'
    case 404:
      return 'Không tìm thấy tài nguyên yêu cầu.'
    case 409:
      return 'Dữ liệu đã tồn tại hoặc xảy ra xung đột.'
    case 422:
      return 'Dữ liệu gửi lên không vượt qua kiểm tra tính hợp lệ.'
    default:
      return status >= 500 ? 'Máy chủ đang gặp sự cố khi xử lý yêu cầu.' : 'Đã có lỗi xảy ra.'
  }
}

/** Lấy thông điệp hiển thị được từ bất kỳ lỗi nào (API hoặc lỗi lạ). */
export function getErrorMessage(error: unknown, fallback = 'Đã có lỗi xảy ra. Vui lòng thử lại.'): string {
  if (isApiError(error)) {
    if (error.fieldErrors && Object.keys(error.fieldErrors).length > 0) {
      return Object.values(error.fieldErrors).join('. ')
    }
    return error.message
  }
  return error instanceof Error ? error.message : fallback
}

export function isApiError(error: unknown): error is ApiError {
  return (
    typeof error === 'object' &&
    error !== null &&
    'status' in error &&
    'code' in error &&
    'message' in error
  )
}
