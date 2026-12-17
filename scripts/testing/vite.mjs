// 测试页面只从显式环境取配置，不加载任何 dotenv 文件。
import { createServer } from '../../app/node_modules/vite/dist/node/index.js';
process.env.VITE_API_BASE = 'http://localhost:8080/api/v1';
const server = await createServer({ root: 'app', envDir: false, server: { port: 5173, strictPort: true } });
await server.listen();
server.printUrls();
