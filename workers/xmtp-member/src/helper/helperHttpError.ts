import { boundedHttpErrorMessage, boundedHttpErrorStatus } from "./errorBoundary.ts";

/** 业务层错误：带 HTTP 状态码，reason 在构造边界脱敏、去控制字符并限长。 */
export class HelperHttpError extends Error {
  readonly status: number;
  constructor(status: number, message: string) {
    super(boundedHttpErrorMessage(message, "helper_error"));
    this.status = boundedHttpErrorStatus(status);
  }
}
HelperHttpError.prototype.name = "HelperHttpError";
