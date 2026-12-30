-- Zenn の記事執筆を支援する telescope 拡張と、その前提となる telescope.nvim です。
-- telescope は普段のファイラには使わず、Zenn コマンド経由でのみ遅延ロードします。
-- 注意: zenn-cli がリポジトリルートでしか正しく動かないため、
-- Zenn コンテンツリポジトリのルートで nvim を起動する必要があります。
return {
  {
    "nvim-telescope/telescope.nvim",
    cmd = "Telescope",
    dependencies = { "nvim-lua/plenary.nvim" },
  },
  {
    "sankantsu/telescope-zenn.nvim",
    dependencies = { "nvim-telescope/telescope.nvim" },
    keys = {
      {
        "<leader>za",
        function()
          require("telescope").extensions.zenn.article_picker()
        end,
        desc = "Zenn 記事を検索して開く",
      },
      {
        "<leader>zn",
        "<cmd>ZennNewArticle<cr>",
        desc = "Zenn 記事を新規作成",
      },
      {
        "<leader>zp",
        "<cmd>ZennPreview<cr>",
        desc = "Zenn プレビューサーバーを起動",
      },
    },
    cmd = { "ZennPreview", "ZennNewArticle" },
    config = function()
      require("telescope").load_extension("zenn")

      -- zenn-cli のプレビューサーバーをバックグラウンドジョブとして起動します。
      -- 画面は奪わず、起動できたら通知で URL を知らせ、ブラウザは zenn-cli 側が開きます。
      -- もう一度実行すると停止します。nvim 終了時にジョブも自動で終了します。
      local preview_job = nil

      local function stop_preview()
        if preview_job then
          vim.fn.jobstop(preview_job)
          preview_job = nil
        end
      end

      vim.api.nvim_create_user_command("ZennPreview", function()
        if preview_job then
          stop_preview()
          vim.notify("Zenn プレビューを停止しました", vim.log.levels.INFO)
          return
        end

        local notified = false
        preview_job = vim.fn.jobstart({ "npx", "zenn", "preview", "--open" }, {
          cwd = vim.fn.getcwd(),
          on_stdout = function(_, data)
            if notified then
              return
            end
            local url = table.concat(data, "\n"):match("(https?://localhost:%d+)")
            if url then
              notified = true
              vim.notify("Zenn プレビュー起動: " .. url, vim.log.levels.INFO)
            end
          end,
          on_exit = function(_, code)
            local was_running = preview_job ~= nil
            preview_job = nil
            if was_running and code ~= 0 and code ~= 143 then
              vim.notify("Zenn プレビューが異常終了しました (code: " .. code .. ")", vim.log.levels.WARN)
            end
          end,
        })

        if preview_job <= 0 then
          preview_job = nil
          vim.notify("Zenn プレビューの起動に失敗しました", vim.log.levels.WARN)
        end
      end, { desc = "zenn-cli のプレビューサーバーを起動/停止" })

      -- slug とタイトルを対話的に聞いて記事を作成し、そのまま開きます。
      -- ピッカー内の c アクションはランダム slug で作成されるだけなので、こちらが主力の作成導線です。
      vim.api.nvim_create_user_command("ZennNewArticle", function()
        vim.ui.input({ prompt = "slug (空欄でランダム): " }, function(slug)
          if slug == nil then
            return
          end
          vim.ui.input({ prompt = "title: " }, function(title)
            if title == nil then
              return
            end

            local cmd = { "npx", "zenn", "new:article", "--machine-readable" }
            if slug ~= "" then
              vim.list_extend(cmd, { "--slug", slug })
            end
            if title ~= "" then
              vim.list_extend(cmd, { "--title", title })
            end

            vim.system(cmd, { text = true }, function(result)
              if result.code ~= 0 then
                vim.notify("記事の作成に失敗しました\n" .. (result.stderr or ""), vim.log.levels.WARN)
                return
              end

              -- zenn-cli は作成したファイルのパスを標準出力に返します。
              -- ANSI の色コードが混じることがあるので除去してからパスを取り出します。
              local stdout = (result.stdout or ""):gsub("\27%[[%d;]*m", "")
              local path = stdout:match("([%w/%-%._]+%.md)")
              vim.schedule(function()
                if path and vim.uv.fs_stat(path) then
                  vim.cmd.edit(vim.fn.fnameescape(path))
                else
                  vim.notify("記事を作成しました: " .. vim.trim(result.stdout or ""), vim.log.levels.INFO)
                end
              end)
            end)
          end)
        end)
      end, { desc = "slug とタイトルを指定して Zenn 記事を作成" })
    end,
  },
}
