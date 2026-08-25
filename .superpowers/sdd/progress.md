# SDD Progress Ledger — SpecModule MCP MVP

Plan: docs/superpowers/plans/2026-08-26-specmodule-mcp-mvp.md
Execution: subagent-driven, 两仓库均 main 直接提交（用户同意 2026-08-26）

- Task 1: complete (library 1d80608..f6f9912, review clean)
  - Minor: __init__.py `__all__` 新增条目未按区块既有排序放置（纯外观）——final review 裁量
- Task 2: complete (library f6f9912..3aaaba6, review clean)
  - Minor: cwd 构造时捕获 vs 惰性求值（brief 规定设计，仅构造后 chdir 才有差异）——final review 裁量
  - Minor: resume/list_checkpoints/ModuleInputStore 的 base_dir 透传无测试覆盖（grep 验证正确，baseline 守护默认路径）——final review 裁量
- Task 3: complete (library 3aaaba6..4d26454, review clean)
- Task 4: complete (mcp ef63860..82b54d8, review clean; 含 mcp 钉版修复)
- Task 5: complete (mcp 82b54d8..8003550, review clean)
  - Minor: test_duplicate_running_rejected 取消后无断言（CancelledError 重抛路径未被锁定）——final review 裁量
- Task 6: complete (mcp 8003550..3f48baa, review clean)
  - Minor: _execute_run 中 tasklist 路径 build_registry 收到 raw template_name（CLI 传 None；summarizer 无影响）——final review 裁量
  - Minor: 无 template/tasklist 时错误文案误导（模板 'None' 未注册）——final review 裁量
- Task 7: complete (mcp 3f48baa..231203c, review clean + tick 覆盖修复复审通过)
  - Minor: peek_tool max_chars 注解应为 int | None（纯注解）——final review 裁量
- Task 8: complete (mcp 231203c..5a00dc9, review clean; StdioServerParameters 适配已核实)
