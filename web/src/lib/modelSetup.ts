/** 工作区已选定后，缺模型密钥时先走配置引导。 */
export function needsModelSetup(model: { key_configured?: boolean } | null | undefined): boolean {
  return Boolean(model) && model?.key_configured === false
}
