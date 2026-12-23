const path = require("path");

module.exports = {
  setupFiles: ["<rootDir>/setup.js"],
  verbose: true,
  preset: "ts-jest/presets/js-with-ts",
  globals: {
    google: {},
    "ts-jest": {
      tsconfig: {
        module: "commonjs",
      },
    },
  },
  moduleNameMapper: {
    // d3 is published as an ES module. Jest loads modules as CommonJS and does
    // not transform node_modules, so tests load the UMD bundle of d3.
    "^d3$": "<rootDir>/node_modules/d3/dist/d3.min.js",
  },
  testEnvironment: "jest-environment-jsdom",
  // JS_TEST_COVERAGE=1 logs coverage and writes coverage/lcov.info, with paths
  // relative to the repo root.
  collectCoverage: Boolean(process.env.JS_TEST_COVERAGE),
  collectCoverageFrom: ["{js,library}/**/*.{js,jsx,ts,tsx}", "!**/*.d.ts"],
  coverageReporters: [
    "text-summary",
    ["lcovonly", { projectRoot: path.resolve(__dirname, "..") }],
  ],
};
