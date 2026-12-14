/** @type {import("next-sitemap").IConfig} */
module.exports = { siteUrl: process.env.SITE_URL || "https://ledgerly.app", generateRobotsTxt: true, exclude: ["/settings", "/admin/*", "/chat", "/invoices/*"] };
