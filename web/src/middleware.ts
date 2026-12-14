import { NextRequest, NextResponse } from "next/server";

export function middleware(request: NextRequest) {
  const { pathname } = request.nextUrl;
  const accept = request.headers.get("accept") || "";

  if (
    request.method === "GET" &&
    (pathname === "/" || pathname === "/methodology") &&
    accept.includes("text/markdown")
  ) {
    const url = request.nextUrl.clone();
    url.pathname = "/agent-choice.md";
    return NextResponse.rewrite(url);
  }

  return NextResponse.next();
}

export const config = {
  matcher: ["/", "/methodology"],
};
