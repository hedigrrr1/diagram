-- Neovim 0.11+. Set DIAGRAM_HOME to the repository root.
local home = assert(vim.env.DIAGRAM_HOME, 'Set DIAGRAM_HOME')
vim.filetype.add({ extension = { cat = 'diagram', df = 'diagram' } })
vim.lsp.config('diagram', {
  cmd = { vim.env.DIAGRAM_PYTHON or 'python3', home .. '/catlang.py', 'lsp' },
  filetypes = { 'diagram' },
  root_markers = { 'diagram.json', '.git' },
})
vim.lsp.enable('diagram')
