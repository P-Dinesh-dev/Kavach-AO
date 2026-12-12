// Base URL of the Kavach API. Set NEXT_PUBLIC_API_URL on Vercel. The localhost fallback is for
// local development only: a production build without the variable gets an empty base instead
// of silently pointing at localhost.
export const API = (
  process.env.NEXT_PUBLIC_API_URL ?? (process.env.NODE_ENV === "production" ? "" : "http://localhost:8001")
).replace(/\/$/, "");
