// CommonJS format required by Turbopack's PostCSS worker in Next.js 16.
// Using postcss.config.mjs (ESM) causes the worker to exit immediately.
module.exports = {
  plugins: {
    "@tailwindcss/postcss": {},
  },
};
