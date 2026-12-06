// Geometry only. Associations and live device state are injected when rendering.
export function spaceDocument({schemaVersion, widthCm, heightCm, rooms, walls, objects}) {
  return structuredClone({schemaVersion, widthCm, heightCm, rooms, walls, objects});
}
export const snap = value => Math.round(value / 20) * 20;
export function snapPoint(point, document) {
  const endpoint = document.walls.flatMap(wall => [wall.start, wall.end]).find(p => Math.hypot(p.xCm-point.xCm,p.yCm-point.yCm) <= 15);
  return endpoint ? {...endpoint} : {xCm: Math.min(document.widthCm,Math.max(0,snap(point.xCm))), yCm: Math.min(document.heightCm,Math.max(0,snap(point.yCm)))};
}
export function newObject(template, xCm, yCm) {
  return {id: crypto.randomUUID(), typeId: template.id, name: template.name, xCm, yCm,
    widthCm: template.defaultWidthCm, depthCm: template.defaultDepthCm, heightCm: template.defaultHeightCm,
    rotationDeg: 0, attributes: Object.fromEntries(template.attributeDefinitions.map(cap => [cap.key, cap.defaultValue]))};
}
