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

import { NamedPlace } from "../shared/types";
import {
  drawD3Map,
  getProjection,
  HOVER_HIGHLIGHTED_CLASS_NAME,
} from "./draw_d3_map";
import { GeoJsonData, GeoJsonFeature } from "./types";

const CONTAINER_WIDTH = 400;
const CONTAINER_HEIGHT = 300;

/**
 * Returns a square region of 10 by 10 degrees.
 * @param geoDcid DCID of the region
 * @param name name of the region
 * @param west longitude of the western edge
 */
function createSquareRegion(
  geoDcid: string,
  name: string,
  west: number
): GeoJsonFeature {
  return {
    type: "Feature",
    id: geoDcid,
    properties: { geoDcid, name },
    geometry: {
      type: "MultiPolygon",
      coordinates: [
        [
          [
            [west, 0],
            [west, 10],
            [west + 10, 10],
            [west + 10, 0],
            [west, 0],
          ],
        ],
      ],
    },
  };
}

afterEach(() => {
  document.body.innerHTML = "";
});

test("map tooltip follows the pointer over a region", () => {
  // Test: Tooltip and highlight when the pointer moves over a map region.
  // Situation: A map of two regions in a 400 px wide container. The pointer
  // moves over Nevada at offset (100, 80). jsdom does not compute offsetX and
  // offsetY, so the event defines them. The jsdom tooltip has size 0.
  // Expectation: The tooltip shows the text for Nevada, 30 px to the right of
  // the pointer and 15 px above it, and only Nevada has the hover class.
  const container = document.createElement("div");
  document.body.append(container);
  // jsdom reports a width of 0, which would clamp the tooltip to the left edge.
  Object.defineProperty(container, "clientWidth", { value: CONTAINER_WIDTH });
  const geoJson: GeoJsonData = {
    type: "FeatureCollection",
    properties: { currentGeo: "country/USA" },
    features: [
      createSquareRegion("geoId/06", "California", 0),
      createSquareRegion("geoId/32", "Nevada", 10),
    ],
  };
  drawD3Map(
    container,
    [{ geoJson, dataValues: {} }],
    CONTAINER_HEIGHT,
    CONTAINER_WIDTH,
    () => undefined,
    (place: NamedPlace) => `Tooltip for ${place.name}`,
    () => true,
    getProjection(
      false,
      "country/USA",
      CONTAINER_WIDTH,
      CONTAINER_HEIGHT,
      geoJson
    )
  );
  const california = container.querySelector("#geoId-06");
  const nevada = container.querySelector("#geoId-32");
  const mousemove = new MouseEvent("mousemove", { bubbles: true });
  Object.defineProperties(mousemove, {
    offsetX: { value: 100 },
    offsetY: { value: 80 },
  });

  nevada.dispatchEvent(mousemove);

  const tooltip = container.querySelector<HTMLDivElement>("#tooltip");
  expect(tooltip.style.display).toBe("block");
  expect(tooltip.textContent).toBe("Tooltip for Nevada");
  expect(tooltip.style.left).toBe("130px");
  expect(tooltip.style.top).toBe("65px");
  expect(nevada.classList.contains(HOVER_HIGHLIGHTED_CLASS_NAME)).toBe(true);
  expect(california.classList.contains(HOVER_HIGHLIGHTED_CLASS_NAME)).toBe(
    false
  );
});
