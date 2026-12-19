// @hey-api/openapi-ts generates code through the TypeScript 6 JavaScript API, which TypeScript 7 no longer ships.
// Give it its own TypeScript 6 instead of the project's TypeScript 7. Remove once Hey API supports TypeScript 7.
function readPackage(pkg) {
  if (pkg.name === "@hey-api/openapi-ts") {
    delete pkg.peerDependencies?.typescript;
    pkg.dependencies = { ...pkg.dependencies, typescript: "^6.0.3" };
  }
  return pkg;
}

module.exports = { hooks: { readPackage } };
