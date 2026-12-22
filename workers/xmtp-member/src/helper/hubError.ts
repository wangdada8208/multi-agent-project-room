import { boundedHttpErrorMessage, boundedHttpErrorStatus } from "./errorBoundary.ts";

export class HubError extends Error {
  readonly status: number;
  readonly revoked: boolean;
  constructor(status: number, message: string, revoked = false) {
    super(boundedHttpErrorMessage(message, "hub_request_failed"));
    this.status = boundedHttpErrorStatus(status, { allowZero: true });
    this.revoked = revoked === true;
    this.name = "HubError";
  }
}
