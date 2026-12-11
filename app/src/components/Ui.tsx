import type { ReactNode } from 'react'
import { Empty, Modal as AntModal, Tag } from 'antd'
import { riskColorHex, riskTint } from '../utils/riskColors'

export function RiskBadge({ level, color, colorValue }: { level: string; color?: string | null; colorValue?: string | null }) {
  const hex = riskColorHex(color, colorValue, level)
  return <Tag style={{ color: hex, borderColor: riskTint(hex, '55'), backgroundColor: riskTint(hex) }}><i className="risk-badge-dot" style={{ backgroundColor: hex }} />{level}</Tag>
}

export function StatusBadge({ status }: { status: string }) {
  const color = status === '已归档' || status === '已处理' ? 'green' : status === '已忽略' ? 'default' : status === '后续跟进' ? 'blue' : 'gold'
  return <Tag color={color}>{status}</Tag>
}

export function Modal({ title, children, onClose, wide = false }: { title: string; children: ReactNode; onClose: () => void; wide?: boolean }) {
  return (
    <AntModal title={title} open onCancel={onClose} footer={null} width={wide ? 1120 : 580} centered destroyOnHidden>
      <div className="modal-scroll">{children}</div>
    </AntModal>
  )
}

export function EmptyState({ title, detail }: { title: string; detail: string }) {
  return <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description={<><strong>{title}</strong><p className="muted">{detail}</p></>} />
}

export function Field({ label, children, hint }: { label: string; children: ReactNode; hint?: string }) {
  return <label className="field"><span>{label}</span>{children}{hint && <small>{hint}</small>}</label>
}
