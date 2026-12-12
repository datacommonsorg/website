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

import ReactDOM from "react-dom";

import { GeoJsonData, GeoJsonFeature } from "../../chart/types";
import { DisasterEventPoint } from "../../types/disaster_event_map_types";
import { EventTypeSpec } from "../../types/subject_page_proto_types";
import { draw } from "./disaster_event_map_tile";

const CONTAINER_WIDTH = 400;
const CONTAINER_HEIGHT = 300;
const PLACE = { dcid: "country/CAN", name: "Canada", types: ["Country"] };

/**
 * Returns the spec of an event type that has no severity filter.
 * @param id id of the event type
 */
function createEventTypeSpec(id: string): EventTypeSpec {
  return {
    id,
    name: id,
    eventTypeDcids: [],
    color: "red",
    defaultSeverityFilter: null,
    displayProp: [],
    endDateProp: [],
  };
}

/**
 * Returns an event at 15 degrees east and 15 degrees north.
 * @param disasterType id of the event type
 * @param placeDcid DCID of the event
 * @param placeName name of the event
 */
function createEventPoint(
  disasterType: string,
  placeDcid: string,
  placeName: string
): DisasterEventPoint {
  return {
    placeDcid,
    placeName,
    latitude: 15,
    longitude: 15,
    disasterType,
    startDate: "2020-01-01",
    severity: {},
    affectedPlaces: [],
    provenanceId: "",
  };
}

/**
 * Returns a GeoJSON collection with one feature.
 * @param geoDcid DCID of the feature
 * @param geometry geometry of the feature
 */
function createGeoJson(
  geoDcid: string,
  geometry: GeoJsonFeature["geometry"]
): GeoJsonData {
  return {
    type: "FeatureCollection",
    properties: { currentGeo: PLACE.dcid },
    features: [
      {
        type: "Feature",
        id: geoDcid,
        properties: { geoDcid, name: geoDcid },
        geometry,
      },
    ],
  };
}

/**
 * Returns a square of 10 by 10 degrees.
 * @param west longitude of the western edge
 */
function createSquare(west: number): GeoJSON.MultiPolygon {
  return {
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
  };
}

let svgContainer: HTMLDivElement;
let infoCard: HTMLDivElement;

beforeEach(() => {
  svgContainer = document.createElement("div");
  infoCard = document.createElement("div");
  document.body.append(svgContainer, infoCard);
});

afterEach(() => {
  // The click handlers render the info card content with ReactDOM.render.
  ReactDOM.unmountComponentAtNode(infoCard);
  document.body.innerHTML = "";
  jest.restoreAllMocks();
});

test.each([
  [".map-polygon-layer path", "Fire 1"],
  [".map-path-layer path", "Cyclone 1"],
  [".map-points-layer circle", "Earthquake 1"],
])(
  "click on %s shows the info card of the event at the pointer",
  (selector: string, eventName: string) => {
    // Test: Info card content and position when an event on the disaster event
    // map is clicked.
    // Situation: A map with one polygon event, one path event, and one point
    // event in a 400 px wide container. The element that the selector matches
    // is clicked at offset (30, 40). jsdom does not compute offsetX and
    // offsetY, so the click defines them. The jsdom info card has size 0.
    // Expectation: The info card is visible, names the clicked event, and is
    // placed at the horizontal pointer position, 5 px above the pointer.

    // jsdom reports a width of 0, which would clamp the info card to the left
    // edge.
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
    const disasterEventData = {
      fire: {
        eventPoints: [createEventPoint("fire", "fire/1", "Fire 1")],
        provenanceInfo: {},
      },
      cyclone: {
        eventPoints: [createEventPoint("cyclone", "cyclone/1", "Cyclone 1")],
        provenanceInfo: {},
      },
      earthquake: {
        eventPoints: [
          createEventPoint("earthquake", "earthquake/1", "Earthquake 1"),
        ],
        provenanceInfo: {},
      },
    };
    draw(
      {
        id: "disaster-event-map",
        title: "",
        place: PLACE,
        enclosedPlaceType: "AdministrativeArea1",
        eventTypeSpec: {
          fire: createEventTypeSpec("fire"),
          cyclone: createEventTypeSpec("cyclone"),
          earthquake: createEventTypeSpec("earthquake"),
        },
        disasterEventData,
        tileSpec: {
          polygonEventTypeKey: ["fire"],
          pathEventTypeKey: ["cyclone"],
          pointEventTypeKey: ["earthquake"],
        },
      },
      {
        baseMapGeoJson: createGeoJson(PLACE.dcid, createSquare(0)),
        isPlaceBaseMap: true,
        polygonGeoJson: { fire: createGeoJson("fire/1", createSquare(10)) },
        pathGeoJson: {
          cyclone: createGeoJson("cyclone/1", {
            type: "MultiLineString",
            coordinates: [
              [
                [0, 0],
                [20, 10],
              ],
            ],
          }),
        },
        parentPlaces: [],
        disasterEventData,
        sources: new Set(),
      },
      svgContainer,
      new Set(["fire", "cyclone", "earthquake"]),
      CONTAINER_HEIGHT,
      CONTAINER_WIDTH,
      undefined,
      infoCard
    );
    const click = new MouseEvent("click", { bubbles: true });
    Object.defineProperties(click, {
      offsetX: { value: 30 },
      offsetY: { value: 40 },
    });

    svgContainer.querySelector(selector).dispatchEvent(click);

    expect(infoCard.style.visibility).toBe("visible");
    expect(
      infoCard.querySelector(".disaster-event-map-info-card-title").textContent
    ).toBe(eventName);
    expect(infoCard.style.left).toBe("30px");
    expect(infoCard.style.top).toBe("35px");
  }
);
