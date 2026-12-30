-- telescope-zenn.nvim の前提となる telescope.nvim です。
-- 普段のファイラには使わず、Zenn コマンド経由でのみ遅延ロードします。
return {
  "nvim-telescope/telescope.nvim",
  cmd = "Telescope",
  dependencies = { "nvim-lua/plenary.nvim" },
}
