export function printingPickupKey(userId: number | undefined, orderId: string) {
  return `printing-pickup:${userId}:${orderId}`
}
