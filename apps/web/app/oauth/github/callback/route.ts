import { bridgeOAuth } from "../../../../lib/oauth-bridge";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

export function GET(request: Request): Promise<Response> {
  return bridgeOAuth(request, false);
}
