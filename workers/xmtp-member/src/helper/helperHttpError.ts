/** 业务层错误：带 HTTP 状态码，reason 由实现方保证不含秘密。 */
export class HelperHttpError extends Error {
  readonly status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}
