import { describe, expect, it } from "vitest";
import { qs } from "../api";
import { duration, int, money, pct, relative, signedMoney } from "../format";

describe("format", () => {
  it("formats money with currency symbols and true minus signs", () => {
    expect(money("51.77", "GBP")).toBe("£51.77");
    expect(money(-5, "GBP")).toBe("−£5.00");
    expect(money("12", "CHF")).toBe("CHF 12.00");
    expect(money(null, "GBP")).toBe("—");
    expect(money("abc", "GBP")).toBe("—");
  });

  it("signs deltas", () => {
    expect(signedMoney("2.00", "GBP")).toBe("+£2.00");
    expect(signedMoney("-5.51", "GBP")).toBe("−£5.51");
    expect(signedMoney("0.00", "GBP")).toBe("£0.00");
    expect(signedMoney(null, "GBP")).toBe("—");
  });

  it("formats durations, rates and counts", () => {
    expect(duration(850)).toBe("850 ms");
    expect(duration(13500)).toBe("13.5 s");
    expect(duration(266259)).toBe("4 min 26 s");
    expect(duration(null)).toBe("—");
    expect(pct(0.9975)).toBe("99.8%");
    expect(pct(null)).toBe("—");
    expect(int(1000)).toBe("1,000");
  });

  it("describes relative time", () => {
    const now = Date.parse("2026-11-28T15:00:00Z");
    expect(relative("2026-11-28T14:59:50Z", now)).toBe("just now");
    expect(relative("2026-11-28T14:30:00Z", now)).toBe("30 min ago");
    expect(relative(null, now)).toBe("never");
  });

  it("builds query strings without empty values", () => {
    expect(qs({ q: "attic", category: "", page: 2, x: undefined, y: null })).toBe("?q=attic&page=2");
    expect(qs({})).toBe("");
  });
});
