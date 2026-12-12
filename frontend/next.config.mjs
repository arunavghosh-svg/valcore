/** Same-origin API proxy: the browser talks to /api on the frontend host, so the
 *  httpOnly SameSite=Strict session cookie works without CORS. */
const API = process.env.VALCORE_API_URL || "http://localhost:8000";
export default {
  output: "standalone",
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${API}/api/:path*` }];
  },
  async headers() {
    return [{ source: "/:path*", headers: [
      { key: "X-Frame-Options", value: "DENY" },
      { key: "X-Content-Type-Options", value: "nosniff" },
      { key: "Referrer-Policy", value: "no-referrer" },
    ] }];
  },
};
