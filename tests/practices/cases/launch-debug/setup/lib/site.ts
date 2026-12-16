// Production and staging set both; development uses the defaults.
export const SITE_URL = process.env.SITE_URL ?? "https://ledgerly.app";
export const DEPLOY_ENV = process.env.DEPLOY_ENV ?? "development";
