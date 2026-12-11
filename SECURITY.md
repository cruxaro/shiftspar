# Security and operating boundary

ShiftSpar is a local workstation simulator. It has no machinery control output, actuator transport or plant access. Its MQTT subscriber accepts only synthetic reading objects from a manually selected loopback broker port. It uses a fixed simulation topic without wildcard expansion. Payload size, schema, event identity, asset coverage and retained messages are checked before ingest. Use a dedicated local broker and private credentials when other processes share the workstation.

The UI uses trusted loopback Host checks, a signed Strict SameSite session, CSRF tokens on mutations, HTML escaping and a restrictive CSP. SQLite uses bound values and a private file, with a WAL transaction enforcing idempotent ingest and state update together. The local owner controls inputs, storage and accounts. Use private paths and keep credentials out of fixtures, logs and scenario files.

Capacity and alert outputs are conditional planning estimates. Missing and stale readings can lower modeled capacity. The forecast is a smoothed two-state model and gives conditional estimates for synthetic operations. Consult the operator before importing any industrial data. Report security issues privately to the workspace owner.
