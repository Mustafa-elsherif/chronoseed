# Changelog

## 1.0.1 (25 December 2026)

- All code now lives in one package, `chronoseed`. Version 1.0.0 installed folders with common names (`core`, `api`, `cli` and others) that could clash with other libraries.
- `python -m chronoseed` works, and the MCP server and the API report the real version.
- The README is written again, and says what the plain install finds and what needs the optional model.

If you set up an MCP client before this version, run `chronoseed mcp-config` again: the server is now `chronoseed.integrations.mcp_server`. Files made with 1.0.0 open as they are.

## 1.0.0 (25 December 2026)

- First stable release: facts with periods, one encrypted `.cseed` file, a command line, an MCP server, an offline web app and transfer to a phone by QR code.
