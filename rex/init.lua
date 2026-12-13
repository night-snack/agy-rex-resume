local agy_except = {
  "acp", "agent", "agents", "changelog", "conversations", "help", "install",
  "login", "logout", "mcp", "mic-serve", "models", "plugin", "plugins",
  "remote-control", "update", "usage",
}

local agy_flags = {
  ["--add-dir"] = { "keep", values = 1 },
  ["--agent"] = { "keep", values = 1 },
  ["--dangerously-skip-permissions"] = "keep",
  ["--effort"] = { "keep", values = 1 },
  ["-i"] = { "drop", values = 1 },
  ["--log-file"] = { "keep", values = 1 },
  ["--mode"] = { "keep", values = 1 },
  ["--model"] = { "keep", values = 1 },
  ["--new-project"] = "drop",
  ["--project"] = { "keep", values = 1 },
  ["--prompt-interactive"] = { "drop", values = 1 },
  ["--remote-agent"] = "keep",
  ["--remote-control"] = "keep",
  ["--sandbox"] = "keep",
  ["--settings"] = { "keep", values = 1 },
}

local function merge_flags(extra)
  local out = {}
  for k, v in pairs(agy_flags) do out[k] = v end
  for k, v in pairs(extra) do out[k] = v end
  return out
end

-- Trust OSC 7577 reports and detect already-resumed `agy --resume <uuid>` across restarts.
rex.set("resume.trust.agy", {
  command = { "agy", { "--resume", "--conversation", "-r" }, rex.match.uuid },
  except = agy_except,
  flags = merge_flags({
    ["-c"] = "drop",
    ["--continue"] = "drop",
    ["--conversation"] = { "drop", values = "optional" },
    ["-r"] = { "drop", values = "optional" },
    ["--resume"] = { "drop", values = "optional" },
  }),
  detect = true,
})

-- Detect fresh interactive `agy` (and `-c/--continue`) before OSC 7577 is reported.
rex.set("resume.trust.agy_new", {
  command = { "agy" },
  except = agy_except,
  flags = merge_flags({ ["-c"] = "keep", ["--continue"] = "keep" }),
  detect = true,
})
