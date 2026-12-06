let seatLifecycleChain: Promise<void> = Promise.resolve();

export function serializedSeatLifecycle<T>(operation: () => Promise<T>): Promise<T> {
  const run = seatLifecycleChain.then(operation);
  seatLifecycleChain = run.then(() => undefined, () => undefined);
  return run;
}
