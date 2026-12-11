/** 风险等级预置色与自定义色值解析，供配置、列表标签和处置按钮共用。 */
export const presetRiskColors = [
  { value: 'red', label: '红色', hex: '#F04438' },
  { value: 'orange', label: '橙色', hex: '#F79009' },
  { value: 'blue', label: '蓝色', hex: '#1677FF' },
  { value: 'green', label: '绿色', hex: '#12B76A' },
  { value: 'purple', label: '紫色', hex: '#7E22CE' },
] as const

export function riskColorHex(color?: string | null, colorValue?: string | null, level?: string) {
  if (colorValue && /^#[0-9A-Fa-f]{6}$/.test(colorValue)) return colorValue
  if (color === 'red' || color === 'orange' || color === 'blue' || color === 'green' || color === 'purple') {
    return presetRiskColors.find((item) => item.value === color)?.hex || '#1677FF'
  }
  if (level === '重大危机') return '#F04438'
  if (level === '严重负面') return '#F79009'
  return '#1677FF'
}

export function riskTint(hex: string, alpha = '14') {
  return /^#[0-9A-Fa-f]{6}$/.test(hex) ? `${hex}${alpha}` : '#E8F1FF'
}
