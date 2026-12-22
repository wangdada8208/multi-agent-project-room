let seatLifecycleChain: Promise<void> = Promise.resolve();

export function serializedSeatLifecycle<T>(operation: () => Promise<T>): Promise<T> {
  if (typeof operation !== "function") {
    return Promise.reject(new TypeError("invalid_seat_lifecycle_operation"));
  }
  const run = seatLifecycleChain.then(operation);
  seatLifecycleChain = run.then(() => undefined, () => undefined);
  return run;
}
