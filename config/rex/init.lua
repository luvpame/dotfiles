rex.bind("ctrl+j>c", "client.tab.new")
rex.bind("ctrl+j>tab", "pane.focus_next")
rex.bind("ctrl+j>shift+\\", "pane.split", { direction = "right" })
rex.bind("ctrl+j>-", "pane.split", { direction = "down" })
rex.bind("ctrl+j>h", "pane.focus", { direction = "left" })
rex.bind("ctrl+j>j", "pane.focus", { direction = "down" })
rex.bind("ctrl+j>k", "pane.focus", { direction = "up" })
rex.bind("ctrl+j>l", "pane.focus", { direction = "right" })
rex.bind("ctrl+j>r", "client.mode.enter", { name = "resize" })
rex.bind("ctrl+j>t", "floating_terminal")
rex.bind("ctrl+j>g", "lazygit_pane")
rex.bind("ctrl+j>b", "repository_picker")

-- Rex.app の rex.exec は PATH が /usr/bin:/bin:/usr/sbin:/sbin だけなので、
-- git は見つかるが rex と gh は見つからない。ログインシェルと同じ場所を前置し、
-- 呼び出し元の PATH はその後ろに残す。
local function command_path_prefix()
  local home = os.getenv("HOME") or ""
  local user = os.getenv("USER") or os.getenv("LOGNAME") or ""
  return table.concat({
    home .. "/.nix-profile/bin",
    "/etc/profiles/per-user/" .. user .. "/bin",
    "/run/current-system/sw/bin",
    "/nix/var/nix/profiles/default/bin",
    "/opt/homebrew/bin",
    "/opt/homebrew/sbin",
    home .. "/.local/bin",
    home .. "/go/bin",
    home .. "/Library/Application Support/com.superlogical.rex/RexServer/Versions/Current/Rex Server.app/Contents/MacOS",
  }, ":")
end

local function exec_argv(argv)
  local command = {
    "/bin/sh", "-c",
    'export PATH="$1${PATH:+:$PATH}"; shift; exec "$@"',
    "rex-exec",
    command_path_prefix(),
  }
  for _, arg in ipairs(argv) do
    command[#command + 1] = arg
  end
  return command
end

local function exec_result(argv, cwd)
  local command = exec_argv(argv)
  local result, err
  if cwd and cwd ~= "" then
    result, err = rex.exec(command, { cwd = cwd })
  else
    result, err = rex.exec(command)
  end
  if result == nil then error(err, 0) end
  if not result.ok then error(result.stderr ~= "" and result.stderr or result.stdout, 0) end
  return result.stdout
end

local function exec_json(argv, cwd)
  local decoded, err = rex.json.decode(exec_result(argv, cwd))
  if decoded == nil then error(err, 0) end
  return decoded
end

local function pick(spec)
  local value, why, detail = rex.ui.pick(spec)
  if value == nil then
    if why ~= "cancelled" then
      rex.log("warn", spec.title .. ": " .. tostring(why) .. (detail and (" " .. detail) or ""))
    end
    return nil
  end
  return value
end

local function terminal_layout(ctx, command)
  local process, err = rex.block.call("com.superlogical.terminal", "process", { block_id = ctx.block_id })
  if err then error(err, 0) end
  local cwd = process.foreground and process.foreground.cwd
  if not cwd then error("Cannot determine the focused terminal's working directory", 0) end
  return rex.layout.block {
    flavor = "com.superlogical.terminal.shell",
    options = { cwd = cwd, command = command },
  }
end

local function switch_repository(path)
  local listed = exec_json({ "rex", "ls", "--json" })
  for _, session in ipairs(listed.sessions or {}) do
    local blocks = exec_json({ "rex", "block", "ls", "-s", session.session_id, "--json" })
    for _, block in ipairs(blocks.blocks or {}) do
      if block.creator_name == "com.superlogical.terminal" then
        local process = exec_json({
          "rex", "block", "call", "-s", session.session_id, "-b", block.block_id, "process",
        })
        local cwd = (process.foreground and process.foreground.cwd) or (process.child and process.child.cwd)
        if cwd == path then
          exec_result({ "rex", "do", "session.select", "session_id=" .. session.session_id })
          return
        end
      end
    end
  end
  local name = path:match("([^/]+)$")
  local created = exec_json({ "rex", "new", name, "-c", path, "--json" })
  exec_result({ "rex", "do", "session.select", "session_id=" .. created.session_id })
end

rex.action {
  name = "floating_terminal",
  title = "Open Floating Terminal",
  run = function(ctx)
    local result, err = rex.session.new_layer {
      bounds = { 0.1, 0.1, 0.8, 0.8 },
      layout = terminal_layout(ctx, { "fish" }),
      focus = true,
    }
    if err then error(err, 0) end
    return result
  end,
}

rex.action {
  name = "repository_picker",
  title = "Switch Repository",
  args = { path = "string?" },
  run = function(ctx, args)
    local path = args.path
    if path == nil or path == "" then
      local items = {}
      local raw = exec_result({ "ghq", "list", "--full-path" })
      for line in raw:gmatch("[^\r\n]+") do
        items[#items + 1] = {
          id = line,
          title = line:match("([^/]+)$"),
          subtitle = line,
          icon = "folder",
        }
      end
      if #items == 0 then
        pick({ title = "Switch Repository", items = { { id = "none", title = "リポジトリはありません" } } })
        return
      end
      path = pick({ title = "Switch Repository", items = items })
      if path == nil or path == "none" then return end
    end
    switch_repository(path)
  end,
}

rex.action {
  name = "lazygit_pane",
  title = "Open Lazygit Pane",
  run = function(ctx)
    local view, err = rex.session.view {}
    if err then error(err, 0) end
    for _, window in ipairs(view.windows) do
      if window.window_id == view.active_window_id then
        for _, layer in ipairs(window.layers) do
          for _, block in ipairs(layer.blocks) do
            if layer.kind == "floating" and block.label == "lazygit-popup" then
              local result, close_err = rex.session.close_layer { layer_id = layer.layer_id }
              if close_err then error(close_err, 0) end
              return result
            end
          end
        end
      end
    end
    local layout = terminal_layout(ctx, { "lazygit" })
    layout.block.label = "lazygit-popup"
    local result, new_err = rex.session.new_layer {
      bounds = { 0.1, 0.1, 0.8, 0.8 },
      layout = layout,
      focus = true,
    }
    if new_err then error(new_err, 0) end
    return result
  end,
}

rex.mode("resize", { exclusive = true })
rex.bind("resize/h", "pane.resize", { direction = "left" })
rex.bind("resize/j", "pane.resize", { direction = "down" })
rex.bind("resize/k", "pane.resize", { direction = "up" })
rex.bind("resize/l", "pane.resize", { direction = "right" })
rex.bind("resize/left", "pane.resize", { direction = "left" })
rex.bind("resize/down", "pane.resize", { direction = "down" })
rex.bind("resize/up", "pane.resize", { direction = "up" })
rex.bind("resize/right", "pane.resize", { direction = "right" })
rex.bind("resize/enter", "client.mode.exit")

-- leaf の managed block は開いている画面に応じて leaf が書き換えるので、
-- Git 管理するこのファイルには置かない。plugin だけを読み、常時出せる action を登録する。
local leaf_plugin = os.getenv("HOME") .. "/.config/rex/plugins/leaf/init.lua"
local leaf_bin = "/etc/profiles/per-user/"
  .. (os.getenv("USER") or os.getenv("LOGNAME") or "")
  .. "/bin/leaf"
local leaf_plugin_file = io.open(leaf_plugin, "r")
if leaf_plugin_file then
  leaf_plugin_file:close()
  dofile(leaf_plugin).setup({
    bin = { leaf_bin },
    path = command_path_prefix(),
  })
else
  rex.log("warn", "leaf plugin is not installed; run just switch")
end
