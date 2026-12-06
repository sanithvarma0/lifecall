import { type OrbDirection, type OrbLook, type OrbOptions, type OrbRender, type OrbShape, type OrbState, type OrbVariant } from "./orb-core.js";
export type { OrbDirection, OrbLook, OrbOptions, OrbRender, OrbShape, OrbState, OrbVariant };
/**
 * An animated status indicator for what an AI agent is doing: a `state`, and optionally one of that
 * state's `variant`s. It draws in the text color, so `text-*` classes tint it, and every orb is
 * tuned to read at 20px. `shape`, `render`, `density`, `dotSize` and `tilt` change how it's drawn.
 * `paused` holds it on its frame. With reduced motion it holds still.
 */
export declare function Orb({ state, variant, size, speed, paused, label, shape, render, density, dotSize, tilt, direction, className, }: OrbOptions & {
    paused?: boolean;
    className?: string;
}): import("react").JSX.Element;
