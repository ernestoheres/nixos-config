local tracer = ...
local api = vim.api
local ns = api.nvim_create_namespace("ml_shapes")
local group = api.nvim_create_augroup("MLShapes", { clear = true })
local watch, job, last, log
local function path(buf)
  return vim.uv.fs_realpath(api.nvim_buf_get_name(buf))
end

local function clear()
  for _, b in ipairs(api.nvim_list_bufs()) do
    if api.nvim_buf_is_loaded(b) then api.nvim_buf_clear_namespace(b, ns, 0, -1) end
  end
end

local function stop()
  watch = nil
  if job then job:kill(15); job = nil end
  clear()
end

local function run(spec)
  if job then return vim.notify("ML trace already running. Use :MLStop to cancel.") end
  if not spec or vim.fn.filereadable(spec.script) == 0 then
    return vim.notify("Select a saved Python script with :MLTrace smoke.py")
  end
  local buffers, files = {}, {}
  for _, b in ipairs(api.nvim_list_bufs()) do
    if api.nvim_buf_is_loaded(b) and vim.bo[b].filetype == "python" then
      local file = path(b)
      if file and vim.startswith(file, spec.cwd .. "/") then
        if vim.bo[b].modified then return vim.notify("Save first: " .. file) end
        buffers[file] = { b, api.nvim_buf_get_changedtick(b) }
        table.insert(files, file)
      end
    end
  end
  local python = vim.g.ml_python or vim.fn.exepath("python3")
  if python == "" then return vim.notify("Set vim.g.ml_python to your project interpreter") end
  local out = vim.fn.tempname()
  last = spec
  clear()
  local handle
  vim.notify("Tracing " .. spec.script)
  handle = vim.system(vim.list_extend({ python, tracer, out, spec.script }, files),
    { cwd = spec.cwd, text = true }, vim.schedule_wrap(function(res)
      local ok, data = pcall(function() return vim.json.decode(table.concat(vim.fn.readfile(out))) end)
      vim.fn.delete(out)
      if job ~= handle then return end
      job = nil
      log = (res.stdout or "") .. "\n" .. (res.stderr or "")
      local count = 0
      for file, rows in pairs(ok and data or {}) do
        local b, tick = unpack(buffers[file] or {})
        if b and api.nvim_buf_is_loaded(b) and path(b) == file and api.nvim_buf_get_changedtick(b) == tick then
          for line, values in pairs(rows) do
            local hints = {}
            for name, value in pairs(values) do
              if type(value) == "string" then table.insert(hints, name .. " " .. value) end
            end
            if #hints > 0 then
              table.sort(hints)
              api.nvim_buf_set_extmark(b, ns, tonumber(line)-1, 0, {
                virt_text = {{ table.concat(hints, " · "), "DiagnosticHint" }},
              })
              count = count + 1
            end
          end
        end
      end
      if res.code ~= 0 or not ok then
        vim.notify("ML trace failed. See :MLLog\n" .. log:sub(-350), vim.log.levels.ERROR)
      else
        vim.notify(("ML trace finished (%d lines)"):format(count))
      end
    end))
  job = handle
end

local function select_script(opts)
  local file = opts.args ~= "" and vim.fn.fnamemodify(opts.args, ":p") or path(0)
  if file and file:match("%.py$") then
    return { script = file, cwd = vim.uv.fs_realpath(vim.fn.getcwd()) }
  end
end

api.nvim_create_user_command("MLTrace", function(o) run(select_script(o)) end, { nargs = "?", complete = "file" })
api.nvim_create_user_command("MLWatch", function(o)
  local spec = select_script(o)
  if not spec or vim.fn.filereadable(spec.script) == 0 then return vim.notify("Choose a Python script") end
  if spec.cwd == "/" then return vim.notify("Change to the project directory first") end
  watch = spec
  vim.notify("Running on Python saves until :MLStop\n" .. spec.script)
  run(spec)
end, { nargs = 1, complete = "file" })
api.nvim_create_user_command("MLStop", stop, {})
api.nvim_create_user_command("MLLog", function()
  vim.cmd("botright new")
  vim.bo.buftype, vim.bo.bufhidden, vim.bo.swapfile = "nofile", "wipe", false
  api.nvim_buf_set_lines(0, 0, -1, false, vim.split(log or "No trace yet", "\n"))
  vim.bo.modifiable = false
end, {})
api.nvim_create_autocmd("BufWritePost", {
  group = group, pattern = "*.py", callback = function(ev)
    if watch and vim.startswith(path(ev.buf) or "", watch.cwd .. "/") then run(watch) end
  end,
})
api.nvim_create_autocmd({"TextChanged", "TextChangedI"}, {
  group = group, pattern = "*.py", callback = function(ev)
    api.nvim_buf_clear_namespace(ev.buf, ns, 0, -1)
  end,
})

local function cell()
  local lines = api.nvim_buf_get_lines(0, 0, -1, false)
  local row = api.nvim_win_get_cursor(0)[1]
  local first, finish = 1, #lines
  for i, line in ipairs(lines) do
    if line:match("^%s*#%s*%%%%") then
      if i > row then finish = i - 1; break end
      first = i + 1
    end
  end
  if first == 1 and finish == #lines then return vim.notify("Add a # %% cell marker first") end
  if first <= finish then vim.fn.MoltenEvaluateRange(first, finish) end
end

api.nvim_create_autocmd("FileType", {
  group = group, pattern = "python", callback = function(ev)
    local function map(key, fn, desc)
      vim.keymap.set("n", "<leader>" .. key, fn, {buffer = ev.buf, desc = desc})
    end
    map("nc", cell, "Molten: run # %% cell")
    map("mr", function() run(last) end, "ML: rerun last trace")
    map("ms", stop, "ML: stop and clear hints")
    map("ml", "<cmd>MLLog<CR>", "ML: show trace output")
    map("mi", function()
      local name = vim.fn.expand("<cword>")
      if name:match("^[%a_][%w_]*$") then
        vim.cmd("MoltenEvaluateArgument print(type(" .. name .. "), {k: getattr(" .. name ..
          ", k, None) for k in ('shape','dtype','device','requires_grad')})")
      end
    end, "Molten: inspect variable in kernel")
  end,
})
