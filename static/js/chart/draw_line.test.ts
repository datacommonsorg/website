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
import { drawLineChart } from "./draw_line";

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

test("line chart hover highlights the data point nearest to the pointer", () => {
  // Test: Highlight and tooltip when the pointer moves over a line chart.
  // Situation: A line chart with three yearly data points and highlighting on
  // hover. jsdom lays out the chart wrapper at the origin, so the pointer
  // position relative to the wrapper equals clientX. The pointer moves next to
  // the last data point and then next to the first one.
  // Expectation: Each time, the highlight dot sits on the data point nearest
  // to the pointer, and the tooltip shows the date and value of that point.
  const container = document.createElement("div");
  document.body.append(container);
  const years = ["2010", "2011", "2012"];
  const values = [10, 20, 30];
  drawLineChart(
    container,
    CONTAINER_WIDTH,
    CONTAINER_HEIGHT,
    [
      new DataGroup(
        "Population",
        years.map(
          (year, i) =>
            new DataPoint(year, values[i], null, null, Date.parse(year))
        )
      ),
    ],
    true,
    {}
  );
  const wrapper = container.firstElementChild;
  const dots = Array.from(container.querySelectorAll("circle.dot"));
  const highlightDot = container.querySelector(".highlight circle");
  const tooltip = container.querySelector<HTMLDivElement>(".draw-tooltip");
  const moveNextTo = (dot: Element): void => {
    wrapper.dispatchEvent(
      new MouseEvent("mousemove", {
        bubbles: true,
        clientX: Number(dot.getAttribute("cx")) - 1,
      })
    );
  };
  const positionOf = (dot: Element): string =>
    `translate(${dot.getAttribute("cx")},${dot.getAttribute("cy")})`;

  wrapper.dispatchEvent(new MouseEvent("mouseover", { bubbles: true }));
  moveNextTo(dots[2]);

  expect(tooltip.style.display).toBe("block");
  expect(tooltip.textContent).toBe("2012: 30");
  expect(highlightDot.getAttribute("transform")).toBe(positionOf(dots[2]));

  moveNextTo(dots[0]);

  expect(tooltip.textContent).toBe("2010: 10");
  expect(highlightDot.getAttribute("transform")).toBe(positionOf(dots[0]));
});

/**
 * Draws a line chart of one series with the values 10, null, and 0, with
 * highlighting on hover, and returns its container.
 */
function drawSeriesWithNullValue(): HTMLDivElement {
  const container = document.createElement("div");
  document.body.append(container);
  const years = ["2010", "2011", "2012"];
  const values = [10, null, 0];
  drawLineChart(
    container,
    CONTAINER_WIDTH,
    CONTAINER_HEIGHT,
    [
      new DataGroup(
        "Population",
        years.map(
          (year, i) =>
            new DataPoint(year, values[i], null, null, Date.parse(year))
        )
      ),
    ],
    true,
    {}
  );
  return container;
}

test("line chart draws the dot of a null value on the zero line", () => {
  // Test: Position of the dot of a data point whose value is null.
  // Situation: A line chart of one series with the values 10, null, and 0.
  // Expectation: The dot of the null value has the vertical position of the
  // dot of the value 0.
  const container = drawSeriesWithNullValue();

  const dots = container.querySelectorAll("circle.dot");

  expect(dots[2].getAttribute("cy")).not.toBeNull();
  expect(dots[1].getAttribute("cy")).toBe(dots[2].getAttribute("cy"));
});

test("line chart hover places the highlight of a null value on the zero line", () => {
  // Test: Position of the highlight dot when the hovered date has a null
  // value.
  // Situation: A line chart of one series with the values 10, null, and 0,
  // with highlighting on hover. The pointer moves next to the data point of
  // the null value.
  // Expectation: The highlight dot is at the horizontal position of that data
  // point and at the vertical position of the dot of the value 0.
  const container = drawSeriesWithNullValue();
  const wrapper = container.firstElementChild;
  const dots = container.querySelectorAll("circle.dot");

  wrapper.dispatchEvent(new MouseEvent("mouseover", { bubbles: true }));
  wrapper.dispatchEvent(
    new MouseEvent("mousemove", {
      bubbles: true,
      clientX: Number(dots[1].getAttribute("cx")) - 1,
    })
  );

  expect(
    container.querySelector(".highlight circle").getAttribute("transform")
  ).toBe(
    `translate(${dots[1].getAttribute("cx")},${dots[2].getAttribute("cy")})`
  );
});
