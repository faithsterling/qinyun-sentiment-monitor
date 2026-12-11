import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { Pagination, Table, type TableProps } from 'antd'

/** 固定表头，正文滚动；统一使用 Ant Design 综合分页。 */
export default function PageTable<RecordType>(props: TableProps<RecordType>) {
  const wrapper = useRef<HTMLDivElement>(null)
  const [bodyHeight, setBodyHeight] = useState(240)
  const paginationConfig = typeof props.pagination === 'object' ? props.pagination : {}
  const [pageSize, setPageSize] = useState(paginationConfig.pageSize || 20)
  const [current, setCurrent] = useState(paginationConfig.current || 1)
  const dataSource = props.dataSource || []
  const pageCount = Math.max(1, Math.ceil(dataSource.length / pageSize))
  const showPagination = props.pagination !== false && !(paginationConfig.hideOnSinglePage && pageCount <= 1)
  const pageItems = props.pagination === false ? dataSource : dataSource.slice((current - 1) * pageSize, current * pageSize)

  useEffect(() => {
    setCurrent((value) => Math.min(value, pageCount))
  }, [pageCount])

  useLayoutEffect(() => {
    const element = wrapper.current
    if (!element) return
    const measure = () => {
      const height = element.getBoundingClientRect().height
      const paginationHeight = showPagination ? 58 : 0
      setBodyHeight(Math.max(140, Math.floor(height - 55 - paginationHeight)))
    }
    measure()
    const observer = new ResizeObserver(measure)
    observer.observe(element)
    return () => observer.disconnect()
  }, [showPagination])

  const goToPage = (page: number) => {
    setCurrent(Math.min(Math.max(1, page), pageCount))
  }

  const changePageSize = (_page: number, size: number) => {
    setPageSize(size)
    setCurrent(1)
  }

  return <div className="page-table-wrap" ref={wrapper}>
    <Table<RecordType> {...props} dataSource={pageItems} pagination={false} scroll={{ ...props.scroll, y: bodyHeight }} />
    {showPagination && <div className="page-pagination">
      <Pagination
        current={current}
        pageSize={pageSize}
        total={dataSource.length}
        onChange={goToPage}
        onShowSizeChange={changePageSize}
        showTotal={(total) => `共 ${total} 条，每页`}
        showSizeChanger
        pageSizeOptions={[10, 20, 50, 100]}
        showQuickJumper
        locale={{ items_per_page: '条', jump_to: '跳至', page: '页', prev_page: '上一页', next_page: '下一页' }}
      />
    </div>}
  </div>
}
