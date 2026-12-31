import { beforeEach, describe, expect, it } from 'vitest'
import { closeProject, ensureProject, listOpenProjects, projects } from './projects'

describe('项目关闭', () => {
  beforeEach(() => {
    localStorage.clear()
    projects.list = []
    projects.sessionsByPath = {}
  })

  it('关闭当前或最后一个项目后，侧栏不再保留已关闭项，但仍可从最近列表找回', () => {
    ensureProject('/tmp/alpha', { expand: true })
    ensureProject('/tmp/beta')
    closeProject('/tmp/alpha')
    expect(listOpenProjects().map((p) => p.path)).toEqual(['/tmp/beta'])
    expect(projects.list.map((p) => p.path)).toEqual(['/tmp/alpha', '/tmp/beta'])

    closeProject('/tmp/beta')
    expect(listOpenProjects()).toEqual([])
    expect(projects.list.map((p) => p.path)).toEqual(['/tmp/alpha', '/tmp/beta'])
  })

  it('重新打开已关闭项目会回到打开列表', () => {
    ensureProject('/tmp/alpha')
    closeProject('/tmp/alpha')
    ensureProject('/tmp/alpha', { expand: true })
    expect(listOpenProjects().map((p) => p.path)).toEqual(['/tmp/alpha'])
  })
})
