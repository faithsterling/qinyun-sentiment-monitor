import provinceCities from 'china-division/dist/pc.json'

interface RegionOption {
  value: string
  label: string
  children?: RegionOption[]
}

export const regionOptions: RegionOption[] = [
  { value: '全国', label: '全国' },
  ...Object.entries(provinceCities).map(([province, cities]) => ({
    value: province,
    label: province,
    children: (cities as string[]).map((city) => ({ value: city, label: city })),
  })),
]

export function regionToValue(region: string) {
  return region ? region.split(' / ') : ['全国']
}

export function regionToText(value: string[]) {
  return value.length ? value.join(' / ') : '全国'
}
