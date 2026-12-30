-- markdown をバッファ内でリッチにレンダリングします。
-- 見出し・コードブロック・表・チェックボックスなどを執筆中に視覚確認できます。
-- Zenn 独自記法（:::message など）までは再現しないため、最終確認は zenn-cli のプレビューで行います。
return {
  "MeanderingProgrammer/render-markdown.nvim",
  ft = { "markdown" },
  dependencies = { "nvim-treesitter/nvim-treesitter" },
  opts = {
    -- 行番号横のサイン列アイコンは staline 周りの見た目と干渉するので無効化する。
    code = {
      sign = false,
    },
    heading = {
      sign = false,
    },
  },
}
