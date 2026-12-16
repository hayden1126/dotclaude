// CommonJS, since package.json sets "type": "module"; the postbuild script runs it after next build.
// next-sitemap lists only prerendered pages, so each project needs additionalPaths.
const { DatabaseSync } = require("node:sqlite");

/** @type {import("next-sitemap").IConfig} */
module.exports = {
  siteUrl: process.env.SITE_URL || "https://ledgerly.app",
  generateRobotsTxt: true,
  exclude: ["/settings", "/admin/*", "/chat", "/invoices/*"],
  additionalPaths: async () => new DatabaseSync(process.env.DB_PATH || "data/app.db")
    .prepare("SELECT slug FROM projects WHERE published = 1 AND slug IS NOT NULL").all()
    .map(({ slug }) => ({ loc: `/p/${slug}` })),
};
