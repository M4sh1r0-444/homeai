import React, { useState } from 'react';
import { createRoot } from 'react-dom/client';
import { create } from 'zustand';
import './style.css';

// Isolated feasibility probe: geometry only; no HTTP, persistence or device control.
const initial = {
  schemaVersion: 1, widthCm: 1200, heightCm: 1000, rooms: [], walls: [],
  objects: Array.from({ length: 50 }, (_, i) => ({
    id: `probe-${i}`, typeId: 'generic', name: `家具 ${i + 1}`,
    xCm: 90 + (i % 10) * 110, yCm: 100 + Math.floor(i / 10) * 160,
    widthCm: 60, depthCm: 70, heightCm: 50, rotationDeg: 0, attributes: {},
  })),
};
const copy = (value) => structuredClone(value);
const useGeometry = create((set) => ({ document: initial,
  replace: (document) => set({ document: copy(document) }),
  move: (id, xCm, yCm) => set(({ document }) => ({
    document: { ...document, objects: document.objects.map((o) => o.id === id ? { ...o, xCm, yCm } : o) },
  })),
}));

function Probe() {
  const { document, move } = useGeometry();
  const [selected, select] = useState(null);
  const [overlay, setOverlay] = useState({});
  const [types, setTypes] = useState({ generic: { name: '通用家具' } });
  const [dragging, drag] = useState(null);
  // The adapter accepts a document, emits selection, and receives an independent overlay.
  window.t00Probe = {
    getDocument: () => copy(useGeometry.getState().document),
    setDocument: (value) => useGeometry.getState().replace(value),
    setDeviceOverlay: (value) => setOverlay(copy(value)),
    setTypes: (value) => setTypes(copy(value)),
    selected: () => selected,
  };
  const point = (event) => {
    const svg = event.currentTarget.ownerSVGElement ?? event.currentTarget;
    return new DOMPoint(event.clientX, event.clientY).matrixTransform(svg.getScreenCTM().inverse());
  };
  return <main>
    <header><p>T00 · 隔离技术原型</p><h1>SVG 坐标与类型适配验证</h1>
      <p>50 件家具 · cm 中心坐标 · 状态独立叠加 · 无后端、无保存、无设备控制</p></header>
    <section>
      <svg id="floorplan" aria-label="技术验证画布" viewBox={`0 0 ${document.widthCm} ${document.heightCm}`}
        onPointerMove={(event) => { if (dragging) { const p = point(event); move(dragging.id, p.x - dragging.dx, p.y - dragging.dy); } }}
        onPointerUp={() => drag(null)} onPointerCancel={() => drag(null)}>
        <defs><pattern id="grid" width="20" height="20" patternUnits="userSpaceOnUse"><path d="M 20 0 L 0 0 0 20" fill="none" stroke="#d8e3e8" strokeWidth="1" /></pattern></defs>
        <rect width={document.widthCm} height={document.heightCm} fill="url(#grid)" />
        {document.objects.map((o) => <g key={o.id} data-object-id={o.id} data-type-id={o.typeId}
          transform={`translate(${o.xCm} ${o.yCm}) rotate(${o.rotationDeg})`}
          onPointerDown={(event) => {
            event.currentTarget.ownerSVGElement.setPointerCapture(event.pointerId);
            const p = point(event); select(o.id); drag({ id: o.id, dx: p.x - o.xCm, dy: p.y - o.yCm });
          }}>
          <rect x={-o.widthCm / 2} y={-o.depthCm / 2} width={o.widthCm} height={o.depthCm} rx="5"
            fill={selected === o.id ? '#cce9ef' : '#e9f0f4'} stroke="#386176" strokeWidth="2" />
          <text textAnchor="middle" dominantBaseline="central" fontSize="13">{types[o.typeId]?.name ?? '通用'}</text>
          {overlay[o.id] && <circle data-overlay="true" cx={o.widthCm / 2} cy={-o.depthCm / 2} r="7" fill="#24a178" />}
        </g>)}
      </svg>
      <aside><h2>验证边界</h2><p>此处仅验证 React、Zustand 和 SVG 的组合。对象均为合成测试数据。</p>
        <p>选中：<output id="selection">{selected ?? '无'}</output></p><p>房间、墙体编辑、服务端几何校验和持久化由后续任务实现。</p></aside>
    </section>
  </main>;
}
createRoot(document.getElementById('root')).render(<Probe />);
