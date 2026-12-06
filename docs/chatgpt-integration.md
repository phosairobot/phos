---
hide:
  - toc
---

# ChatGPT integration

ChatGPT supports custom MCP connections in supported plans and environments;
availability and setup requirements can change. Consult OpenAI's current
[custom MCP server instructions](https://help.openai.com/en/articles/12584461-connecting-custom-mcp-servers-in-chatgpt)
for plan, workspace, and client requirements. OpenAI currently lists full MCP
support for Business and Enterprise/Edu on the web, with read/fetch-only custom
connections for Pro; verify current plan access before setup.

## PHOS compatibility status

The PHOS MCP endpoint uses Streamable HTTP and bearer authentication. PHOS's
current observer credential is a static bearer token. OpenAI's current
[plugin authentication documentation](https://developers.openai.com/plugins/build/auth)
describes OAuth for user authorization and its plugin package format also
documents API-key authentication for fixed bearer tokens. That establishes a
possible auth mapping, but PHOS does not ship a ChatGPT plugin manifest or an
OAuth/API-key setup adapter, and this repository's PHOS-to-ChatGPT connection
has not been validated. Treat direct ChatGPT setup as **unverified**; confirm
that the current ChatGPT connection UI can securely configure PHOS's bearer
scheme and map it to a dedicated PHOS observer identity before relying on it.
Do not disable PHOS authentication to work around a setup mismatch.

ChatGPT also needs to reach the MCP endpoint. A local loopback endpoint such as
`http://127.0.0.1:8001/mcp` is not a public remote endpoint. OpenAI documents
HTTPS and a [Secure MCP Tunnel](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels)
for reaching a private MCP server. A tunnel addresses network reachability; it
does not convert static bearer authentication into OAuth or add an OAuth
authorization service to PHOS.

## Safe connection checklist

Before connecting PHOS directly to ChatGPT, an operator needs an
supported authentication configuration that maps the selected credential to a
dedicated PHOS agent identity, plus a supported reachable endpoint. If the
ChatGPT connection cannot securely supply PHOS's fixed bearer token, an
OAuth-aware adapter would be needed; this repository does not provide one. Do
not expose the loopback MCP listener publicly or share an observer token as a
workaround.

When those prerequisites are provided, follow OpenAI's current
[custom MCP server instructions](https://help.openai.com/en/articles/12584461-connecting-custom-mcp-servers-in-chatgpt) to
add the custom MCP server, configure its supported authentication mode, review
discovered tools, and validate access using a read-only PHOS agent. If the
selected mode is API-key bearer instead of OAuth, follow that mode's credential
setup.
PHOS continues to
enforce its own authorization on every protected operation; tool discovery is
not permission. For a supported local integration path today, see the
[OpenAI Agents SDK guide](openai-agents-sdk.md), which uses PHOS's bearer
transport directly. Its agent run requires an OpenAI API request and may incur
charges.
