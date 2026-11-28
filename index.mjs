// The HTTP service is managed independently by systemd. A plugin-host
// restart must never tear down the public portal or hold its port.
export default async function QuotaPortal() { return {} }
