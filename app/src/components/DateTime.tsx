import type { CSSProperties } from 'react'
import { DatePicker } from 'antd'
import dayjs, { type Dayjs } from 'dayjs'
import { DATE_TIME_FORMAT } from '../utils/dateTime'

interface RangeProps {
  start: string
  end: string
  onChange: (start: string, end: string) => void
  style?: CSSProperties
}

export function SecondRangePicker({ start, end, onChange, style }: RangeProps) {
  const value = start && end ? [dayjs(start), dayjs(end)] as [Dayjs, Dayjs] : null
  return <DatePicker.RangePicker
    showTime={{ format: 'HH:mm:ss' }}
    format={DATE_TIME_FORMAT}
    value={value}
    placeholder={['开始时间', '结束时间']}
    style={{ width: 350, ...style }}
    onChange={(_, values) => onChange(values[0] || '', values[1] || '')}
  />
}

interface SingleProps {
  value: string
  onChange: (value: string) => void
  placeholder?: string
}

export function SecondDatePicker({ value, onChange, placeholder = '请选择时间' }: SingleProps) {
  return <DatePicker
    showTime={{ format: 'HH:mm:ss' }}
    format={DATE_TIME_FORMAT}
    value={value ? dayjs(value) : null}
    placeholder={placeholder}
    style={{ width: '100%' }}
    onChange={(_, formatted) => onChange(formatted || '')}
  />
}
