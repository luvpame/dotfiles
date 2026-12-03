-- Catppuccin Latte を透過背景で読み込みます。
return {
  "catppuccin/nvim",
  name = "catppuccin",
  priority = 1000,
  lazy = false,
  opts = {
    flavour = "latte",
    transparent_background = true,
    float = {
      transparent = true,
    },
    auto_integrations = false,
    integrations = {
      blink_cmp = true,
      diffview = true,
      fidget = true,
      gitsigns = true,
      lsp_trouble = true,
      mini = true,
      navic = true,
      noice = true,
      nvim_surround = true,
      octo = true,
      snacks = {
        enabled = true,
        indent_scope_color = "lavender",
      },
      treesitter_context = true,
      which_key = true,
    },
  },
  config = function(_, opts)
    require("catppuccin").setup(opts)
    vim.cmd.colorscheme("catppuccin-latte")
  end,
}
