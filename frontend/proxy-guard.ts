/** The dev and preview servers forward /api from this computer, so the backend sees every client as local.
 *  For a client on another computer (possible only with `vite --host`), say so; the backend then refuses it
 *  any model. This is not authentication: the rest of the API still has none. */
const LOOPBACK = /^(?:::1|(?:::ffff:)?127(?:\.\d{1,3}){3})$/

export function markOtherComputer(
  proxyReq: { setHeader(name: string, value: string): unknown },
  req: { socket: { remoteAddress?: string } },
): void {
  const address = req.socket.remoteAddress ?? ''
  if (!LOOPBACK.test(address)) proxyReq.setHeader('x-forwarded-for', address || 'unknown')
}
