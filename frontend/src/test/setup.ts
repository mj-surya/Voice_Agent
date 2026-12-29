import "@testing-library/jest-dom/vitest";
import { afterEach, vi } from "vitest";
import { cleanup } from "@testing-library/react";

afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); localStorage.clear(); });

// Recharts' ResponsiveContainer needs ResizeObserver in jsdom
globalThis.ResizeObserver = class { observe() {} unobserve() {} disconnect() {} } as any;
