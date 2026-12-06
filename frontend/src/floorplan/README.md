本目录是 T06～T10 原创 SVG 2D 编辑器。adapter.js 仅适配 cm/中心坐标/顺时针角度和空间DTO；Editor.jsx 负责画墙、20cm网格、15cm端点捕捉、拖放、移动、旋转、缩放与平移；Properties.jsx 修改静态属性。spaceStore负责800ms防抖、单请求保存、冲突草稿、纯空间撤销/重做；已保存删除恢复为新ID。

图元选择通过家具投影找到deviceId，再选中共享deviceStore；实时状态只在渲染时叠加，不进入文档、撤销历史或可移植导出。所有保存、物品/房间便捷CRUD和导入最终都经过后端FloorplanService。代码与素材均为本项目原创，未复制Home3D。
