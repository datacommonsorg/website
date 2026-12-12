/**
 * Copyright 2026 Google LLC
 *
 * Licensed under the Apache License, Version 2.0 (the "License");
 * you may not use this file except in compliance with the License.
 * You may obtain a copy of the License at
 *
 *      http://www.apache.org/licenses/LICENSE-2.0
 *
 * Unless required by applicable law or agreed to in writing, software
 * distributed under the License is distributed on an "AS IS" BASIS,
 * WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 * See the License for the specific language governing permissions and
 * limitations under the License.
 */

import { DataGroup, DataPoint } from "./base";
import { drawGroupBarChart } from "./draw_bar";

declare global {
  interface SVGElement {
    getComputedTextLength(): number;
    getBBox(): {
      x: number;
      y: number;
      width: number;
      height: number;
    };
  }
}

const CONTAINER_WIDTH = 400;
const CONTAINER_HEIGHT = 300;

beforeAll(() => {
  // jsdom does not implement SVG text measurement.
  SVGElement.prototype.getComputedTextLength = (): number => 50;
  SVGElement.prototype.getBBox = (): {
    x: number;
    y: number;
    width: number;
    height: number;
  } => ({ x: 0, y: 0, width: 50, height: 12 });
});

afterEach(() => {
  document.body.innerHTML = "";
});

test("bar tooltip is placed next to the pointer", () => {
  // Test: Tooltip content and position when the pointer moves over a bar.
  // Situation: A grouped bar chart with tooltips enabled. jsdom lays out every
  // element at the origin with size 0, so the pointer position relative to the
  // chart container equals clientX and clientY, and the pointer is in the top
  // left quadrant of the chart area.
  // Expectation: The tooltip names the hovered bar and is offset 10 px to the
  // right of and below the pointer.
  const container = document.createElement("div");
  document.body.append(container);
  drawGroupBarChart(
    container,
    "bar-chart",
    CONTAINER_WIDTH,
    CONTAINER_HEIGHT,
    [
      new DataGroup("California", [
        new DataPoint("Population", 39, "geoId/06", null, null, "2020"),
      ]),
      new DataGroup("Nevada", [
        new DataPoint("Population", 3, "geoId/32", null, null, "2020"),
      ]),
    ],
    { showTooltipOnHover: true }
  );
  const bar = container.querySelector("rect[data-dcid='geoId/32']");

  bar.dispatchEvent(new MouseEvent("mouseover", { bubbles: true }));
  bar.dispatchEvent(
    new MouseEvent("mousemove", { bubbles: true, clientX: 30, clientY: 40 })
  );

  const tooltip = container.querySelector<HTMLDivElement>(".draw-tooltip");
  expect(tooltip.style.display).toBe("block");
  expect(tooltip.textContent).toContain("Nevada");
  expect(tooltip.textContent).toContain("Population (2020): 3");
  expect(tooltip.style.left).toBe("40px");
  expect(tooltip.style.top).toBe("50px");
});

test("bar of a null value has height zero", () => {
  // Test: Height of the bar of a data point whose value is null.
  // Situation: A grouped bar chart of two places. The value of Nevada is null.
  // Expectation: The bar of Nevada has the height 0.
  const container = document.createElement("div");
  document.body.append(container);

  drawGroupBarChart(
    container,
    "bar-chart",
    CONTAINER_WIDTH,
    CONTAINER_HEIGHT,
    [
      new DataGroup("California", [
        new DataPoint("Population", 39, "geoId/06", null, null, "2020"),
      ]),
      new DataGroup("Nevada", [
        new DataPoint("Population", null, "geoId/32", null, null, "2020"),
      ]),
    ],
    {}
  );

  expect(
    container.querySelector("rect[data-dcid='geoId/32']").getAttribute("height")
  ).toBe("0");
});
