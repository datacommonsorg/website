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

import React from "react";
import ReactDOM from "react-dom";

import { drawScatter, Point } from "./draw_scatter";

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

const POINTS: { [placeDcid: string]: Point } = {
  "geoId/06": {
    place: { dcid: "geoId/06", name: "California" },
    xVal: 1,
    yVal: 10,
    xDate: "2020",
    yDate: "2020",
  },
  "geoId/32": {
    place: { dcid: "geoId/32", name: "Nevada" },
    xVal: 2,
    yVal: 20,
    xDate: "2020",
    yDate: "2020",
  },
};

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

let svgContainer: HTMLDivElement;
let tooltip: HTMLDivElement;

beforeEach(() => {
  svgContainer = document.createElement("div");
  tooltip = document.createElement("div");
  document.body.append(svgContainer, tooltip);
});

afterEach(() => {
  // drawScatter renders the tooltip content with ReactDOM.render.
  ReactDOM.unmountComponentAtNode(tooltip);
  document.body.innerHTML = "";
  jest.restoreAllMocks();
});

/**
 * Draws a scatter plot of POINTS in svgContainer and returns the point of
 * Nevada.
 * @param redirectAction function to run when a point is clicked
 */
function draw(redirectAction: (placeDcid: string) => void): SVGCircleElement {
  // jsdom reports a width of 0, which would clamp the tooltip to the left edge.
  jest.spyOn(svgContainer, "getBoundingClientRect").mockReturnValue({
    x: 0,
    y: 0,
    left: 0,
    top: 0,
    right: CONTAINER_WIDTH,
    bottom: CONTAINER_HEIGHT,
    width: CONTAINER_WIDTH,
    height: CONTAINER_HEIGHT,
    toJSON: () => ({}),
  });
  drawScatter(
    svgContainer,
    tooltip,
    {
      width: CONTAINER_WIDTH,
      height: CONTAINER_HEIGHT,
      xLabel: "X",
      yLabel: "Y",
      xUnit: "",
      yUnit: "",
    },
    {
      xPerCapita: false,
      yPerCapita: false,
      xLog: false,
      yLog: false,
      showQuadrants: false,
      showDensity: false,
      showPopulation: "",
      showLabels: false,
      showRegression: false,
      highlightPoints: [],
    },
    POINTS,
    redirectAction,
    (point: Point) => React.createElement("span", null, point.place.name)
  );
  // Circles are in the order of Object.values(POINTS).
  return svgContainer.querySelectorAll("circle")[1];
}

test("scatter tooltip is placed next to the pointer", () => {
  // Test: Tooltip content and position when the pointer enters a point.
  // Situation: A scatter plot of two places. The pointer enters the point of
  // Nevada at offset (30, 40) within a 400 px wide container. jsdom does not
  // compute offsetX and offsetY, so the event defines them.
  // Expectation: The tooltip is visible, names Nevada, and is offset 5 px to
  // the right of the pointer and 5 px above it (the jsdom tooltip has height 0).
  const nevadaPoint = draw(jest.fn());
  const mouseover = new MouseEvent("mouseover", { bubbles: true });
  Object.defineProperties(mouseover, {
    offsetX: { value: 30 },
    offsetY: { value: 40 },
  });

  nevadaPoint.dispatchEvent(mouseover);

  expect(tooltip.style.visibility).toBe("visible");
  expect(tooltip.textContent).toBe("Nevada");
  expect(tooltip.style.left).toBe("35px");
  expect(tooltip.style.top).toBe("35px");
});

test("scatter point click redirects to the clicked place", () => {
  // Test: Click on a point of the scatter plot.
  // Situation: A scatter plot of two places. The point of Nevada is clicked.
  // Expectation: The redirect action receives the DCID of Nevada.
  const redirectAction = jest.fn();
  const nevadaPoint = draw(redirectAction);

  nevadaPoint.dispatchEvent(new MouseEvent("click", { bubbles: true }));

  expect(redirectAction.mock.calls).toEqual([["geoId/32"]]);
});
