import { describe, expect, it } from 'vitest'
import { dueIn, label, priorityTone, STATUS_LABEL, statusTone } from './format'
import { LANGUAGES, t } from './i18n'
import locales from './locales.json'
import { isEcho } from './useVoiceAgent'

describe('format helpers', () => {
  it('maps statuses to tones and labels', () => {
    expect(statusTone('completed')).toBe('ok')
    expect(statusTone('blocked')).toBe('danger')
    expect(statusTone('pending_verification')).toBe('warn')
    expect(label(STATUS_LABEL, 'pending_verification')).toBe('Awaiting verification')
    expect(label(STATUS_LABEL, 'some_new_state')).toBe('Some new state')
  })
  it('priority tones', () => {
    expect(priorityTone('critical')).toBe('danger')
    expect(priorityTone('low')).toBe('neutral')
  })
  it('due-in text', () => {
    expect(dueIn(new Date(Date.now() + 5 * 3600e3).toISOString())).toMatch(/due in [45] h/)
    expect(dueIn(new Date(Date.now() - 48 * 3600e3).toISOString())).toMatch(/overdue by 2 d/)
  })
  it('has every string in all 23 languages, with English fallback for unknown codes', () => {
    expect(t('hi', 'submitReport')).toBe('रिपोर्ट भेजें')
    expect(t('ta', 'submitReport')).toMatch(/[஀-௿]/) // Tamil script
    expect(t('xx', 'submitReport')).toBe('Submit report')
    expect(LANGUAGES).toHaveLength(23)
    const en = Object.keys(locales.en)
    for (const l of LANGUAGES) expect(Object.keys((locales as Record<string, object>)[l.code]).sort()).toEqual([...en].sort())
  })
  it('detects echo of the assistant’s own voice but not a real interruption', () => {
    expect(isEcho('please submit the report', 'Shall I submit the report please')).toBe(true)
    expect(isEcho('wait no it is near the temple', 'Shall I submit the report')).toBe(false)
  })
})
