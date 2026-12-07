// 命令面板的纯过滤逻辑：按 label/keywords 做大小写不敏感匹配，空查询返回全部。
export interface FilterableCommand {
  label: string
  keywords: string
  disabled?: () => boolean
}

export function filterCommands<T extends FilterableCommand>(commands: T[], query: string): T[] {
  const q = query.trim().toLowerCase()
  if (!q) return commands
  return commands.filter(
    (c) => c.label.toLowerCase().includes(q) || c.keywords.toLowerCase().includes(q),
  )
}

// 按命令首次出现的 group 排序，保留分组顺序。
export function groupOrder<T extends { group: string }>(commands: T[]): string[] {
  const seen: string[] = []
  for (const c of commands) {
    if (!seen.includes(c.group)) seen.push(c.group)
  }
  return seen
}
