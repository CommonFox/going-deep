/** The TypeScript twin of `src/gold/trade_eval.py`, held to the same hand-typed cases the Python
 * tests read (`tests/fixtures/trade_eval_cases.json`). */
import { describe, expect, it } from 'vitest'
import cases from '../../../tests/fixtures/trade_eval_cases.json'
import { evaluateTrade, type TradeInput } from './tradeEval'

type Case = TradeInput & { name: string; expected?: Record<string, any>; expect_error?: boolean }
const all = cases.cases as unknown as Case[]

describe('evaluateTrade shared cases', () => {
  for (const c of all.filter((c) => c.expected)) {
    it(c.name, () => {
      const result = evaluateTrade(c)
      for (const [side, want] of Object.entries(c.expected!)) {
        const got = result[side] as any
        for (const key of ['before', 'after']) {
          expect(Object.keys(got[key]).sort()).toEqual(Object.keys(want[key]).sort())
          for (const week of Object.keys(want[key])) expect(got[key][week]).toBeCloseTo(want[key][week])
        }
        expect(got.regular_change).toBeCloseTo(want.regular_change)
        expect(got.playoff_change).toBeCloseTo(want.playoff_change)
        expect(got.trade_value_change).toBeCloseTo(want.trade_value_change)
        expect(got.dropped).toEqual(want.dropped)
        expect(got.unprojected).toEqual(want.unprojected ?? [])
      }
    })
  }
  for (const c of all.filter((c) => c.expect_error)) {
    it(c.name, () => {
      expect(() => evaluateTrade(c)).toThrow()
    })
  }
})
