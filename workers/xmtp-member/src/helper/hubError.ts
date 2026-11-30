export class HubError extends Error {
  readonly status: number;
  readonly revoked: boolean;
  constructor(status: number, message: string, revoked = false) {
    super(message);
    this.status = status;
    this.revoked = revoked;
  }
}
