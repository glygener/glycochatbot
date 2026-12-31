/**
 * Addresses used by the chatbot. Do not use direct urls in the code.
 */
// The path the app is served from: "/", or for example "/glycochat/" behind a reverse proxy. This
// code is in a folder just below it (assets/ when built, src/ in development).
const here = import.meta.url;
export const APP_PATH = /^https?:/.test(here) ? new URL("..", here).pathname : "/";
export const CHATBOT_API = `${APP_PATH}chatbot_api`; // passed on to the backend by the web server
// INTERFACE_TOKEN of the server, for the requests before sign-in. The web server puts it in the page.
export const CHATBOT_TOKEN = document.querySelector('meta[name="chatbot-token"]')?.content ?? "";
export const GLYGEN = "https://www.glygen.org/";
export const GLYGEN_CONTACT = "https://www.glygen.org/contact-us/";
export const NIGMS = "https://www.nigms.nih.gov/";
export const GRANT_DETAILS = "https://reporter.nih.gov/project-details/10494610";
export const NIH_COMMONFUND = "https://commonfund.nih.gov";
export const GRANT_DETAILS_COMMONFUND = "https://reporter.nih.gov/project-details/10397274";
