import RequirePermission from './components/RequirePermission';
import { lazy, Suspense, useEffect } from 'react';
import { BrowserRouter, Route, Routes, useLocation } from 'react-router-dom';
import DashboardLayout from './layouts/DashboardLayout';
import AuthGuard from './components/AuthGuard';

const Dashboard = lazy(() => import('./pages/Dashboard'));
const Login = lazy(() => import('./pages/Login'));
const Profile = lazy(() => import('./pages/Profile'));
const AgentList = lazy(() => import('./pages/agent/List'));
const AgentCreate = lazy(() => import('./pages/agent/Create'));
const AgentDetail = lazy(() => import('./pages/agent/Detail'));
const AgentTest = lazy(() => import('./pages/agent/Test'));
const AgentVersions = lazy(() => import('./pages/agent/Versions'));
const AgentMonitor = lazy(() => import('./pages/agent/Monitor'));
const ModelList = lazy(() => import('./pages/model/List'));
const ModelProviders = lazy(() => import('./pages/model/Providers'));
const ModelCreate = lazy(() => import('./pages/model/Create'));
const ModelTest = lazy(() => import('./pages/model/Test'));
const PromptList = lazy(() => import('./pages/prompt/List'));
const PromptCreate = lazy(() => import('./pages/prompt/Create'));
const PromptVersions = lazy(() => import('./pages/prompt/Versions'));
const KnowledgeList = lazy(() => import('./pages/knowledge/List'));
const KnowledgeCreate = lazy(() => import('./pages/knowledge/Create'));
const KnowledgeDetail = lazy(() => import('./pages/knowledge/Detail'));
const KnowledgeDocuments = lazy(() => import('./pages/knowledge/Documents'));
const KnowledgeSegments = lazy(() => import('./pages/knowledge/Segments'));
const KnowledgeTest = lazy(() => import('./pages/knowledge/Test'));
const Datasources = lazy(() => import('./pages/tool/Datasources'));
const ToolList = lazy(() => import('./pages/tool/List'));
const ToolCreate = lazy(() => import('./pages/tool/Create'));
const ToolDetail = lazy(() => import('./pages/tool/Detail'));
const ConversationList = lazy(() => import('./pages/conversation/List'));
const ConversationDetail = lazy(() => import('./pages/conversation/Detail'));
const AnalyticsUsage = lazy(() => import('./pages/analytics/Usage'));
const AnalyticsCosts = lazy(() => import('./pages/analytics/Costs'));
const AnalyticsEvaluation = lazy(() => import('./pages/analytics/Evaluation'));
const SystemUsers = lazy(() => import('./pages/system/Users'));
const SystemRoles = lazy(() => import('./pages/system/Roles'));
const SystemPermissions = lazy(() => import('./pages/system/Permissions'));
const SystemApiKeys = lazy(() => import('./pages/system/ApiKeys'));
const SystemAudit = lazy(() => import('./pages/system/Audit'));
const SystemAlerts = lazy(() => import('./pages/system/Alerts'));
const SystemSettings = lazy(() => import('./pages/system/Settings'));

const pageTitles: Record<string, string> = {
  '/': '工作台',
  '/profile': '个人中心',
  '/agents': 'Agent 管理',
  '/models': '模型管理',
  '/prompts': 'Prompt 管理',
  '/knowledge': '知识库',
  '/tools': '工具管理',
  '/conversations': '对话日志',
  '/analytics': '用量统计',
  '/analytics/costs': '费用统计',
  '/analytics/evaluation': '效果评估',
  '/system/users': '用户管理',
  '/system/roles': '角色管理',
  '/system/permissions': '权限管理',
  '/system/api-keys': 'API Key',
  '/system/audit': '审计日志',
  '/system/alerts': '告警规则',
  '/system/settings': '系统配置',
};

function RouteTitle() {
  const { pathname } = useLocation();
  useEffect(() => {
    const siteName = document.documentElement.dataset.siteName || '辰光 Agent 平台';
    const page = pageTitles[pathname] || (pathname === '/login' ? '登录' : '页面');
    document.title = `${siteName} - ${page}`;
  }, [pathname]);
  return null;
}

function NotFound() {
  return (
    <main className="grid min-h-screen place-items-center p-6 text-center">
      <div>
        <h1 className="text-4xl font-bold">404</h1>
        <p className="mt-2 text-muted-foreground">没有找到这个页面。</p>
        <a className="mt-4 inline-block text-primary underline" href="/">
          返回工作台
        </a>
      </div>
    </main>
  );
}

function LoadingPage() {
  return (
    <div className="grid min-h-screen place-items-center text-muted-foreground">页面加载中…</div>
  );
}

function App() {
  return (
    <BrowserRouter>
      <RouteTitle />
      <Suspense fallback={<LoadingPage />}>
        <Routes>
          <Route path="/login" element={<Login />} />
          <Route
            path="/"
            element={
              <AuthGuard>
                <DashboardLayout />
              </AuthGuard>
            }
          >
            <Route index element={<Dashboard />} />
            <Route path="profile" element={<Profile />} />
            <Route
              path="agents"
              element={
                <RequirePermission code="agent:read">
                  <AgentList />
                </RequirePermission>
              }
            />
            <Route
              path="agents/create"
              element={
                <RequirePermission code="agent:create">
                  <AgentCreate />
                </RequirePermission>
              }
            />
            <Route
              path="agents/:id"
              element={
                <RequirePermission code="agent:read">
                  <AgentDetail />
                </RequirePermission>
              }
            />
            <Route
              path="agents/:id/edit"
              element={
                <RequirePermission code="agent:update">
                  <AgentCreate />
                </RequirePermission>
              }
            />
            <Route
              path="agents/:id/test"
              element={
                <RequirePermission code="agent:debug">
                  <AgentTest />
                </RequirePermission>
              }
            />
            <Route
              path="agents/:id/versions"
              element={
                <RequirePermission code="agent:read">
                  <AgentVersions />
                </RequirePermission>
              }
            />
            <Route
              path="agents/:id/monitor"
              element={
                <RequirePermission code="agent:read">
                  <AgentMonitor />
                </RequirePermission>
              }
            />
            <Route
              path="models"
              element={
                <RequirePermission code="model:read">
                  <ModelList />
                </RequirePermission>
              }
            />
            <Route
              path="models/create"
              element={
                <RequirePermission code="model:create">
                  <ModelCreate />
                </RequirePermission>
              }
            />
            <Route
              path="models/:id/edit"
              element={
                <RequirePermission code="model:update">
                  <ModelCreate />
                </RequirePermission>
              }
            />
            <Route
              path="models/:id/test"
              element={
                <RequirePermission code="model:test">
                  <ModelTest />
                </RequirePermission>
              }
            />
            <Route
              path="models/providers"
              element={
                <RequirePermission code="provider:read">
                  <ModelProviders />
                </RequirePermission>
              }
            />
            <Route
              path="prompts"
              element={
                <RequirePermission code="prompt:read">
                  <PromptList />
                </RequirePermission>
              }
            />
            <Route
              path="prompts/create"
              element={
                <RequirePermission code="prompt:create">
                  <PromptCreate />
                </RequirePermission>
              }
            />
            <Route
              path="prompts/:id/edit"
              element={
                <RequirePermission code="prompt:update">
                  <PromptCreate />
                </RequirePermission>
              }
            />
            <Route
              path="prompts/:id/versions"
              element={
                <RequirePermission code="prompt:read">
                  <PromptVersions />
                </RequirePermission>
              }
            />
            <Route
              path="knowledge"
              element={
                <RequirePermission code="knowledge:read">
                  <KnowledgeList />
                </RequirePermission>
              }
            />
            <Route
              path="knowledge/create"
              element={
                <RequirePermission code="knowledge:create">
                  <KnowledgeCreate />
                </RequirePermission>
              }
            />
            <Route
              path="knowledge/:id"
              element={
                <RequirePermission code="knowledge:read">
                  <KnowledgeDetail />
                </RequirePermission>
              }
            />
            <Route
              path="knowledge/:id/documents"
              element={
                <RequirePermission code="knowledge:read">
                  <KnowledgeDocuments />
                </RequirePermission>
              }
            />
            <Route
              path="knowledge/:id/segments"
              element={
                <RequirePermission code="knowledge:read">
                  <KnowledgeSegments />
                </RequirePermission>
              }
            />
            <Route
              path="knowledge/:id/test"
              element={
                <RequirePermission code="knowledge:read">
                  <KnowledgeTest />
                </RequirePermission>
              }
            />
            <Route
              path="tools/datasources"
              element={
                <RequirePermission code="datasource:read">
                  <Datasources />
                </RequirePermission>
              }
            />
            <Route
              path="tools"
              element={
                <RequirePermission code="tool:read">
                  <ToolList />
                </RequirePermission>
              }
            />
            <Route
              path="tools/create"
              element={
                <RequirePermission code="tool:create">
                  <ToolCreate />
                </RequirePermission>
              }
            />
            <Route
              path="tools/:id/edit"
              element={
                <RequirePermission code="tool:update">
                  <ToolCreate />
                </RequirePermission>
              }
            />
            <Route
              path="tools/:id"
              element={
                <RequirePermission code="tool:read">
                  <ToolDetail />
                </RequirePermission>
              }
            />
            <Route
              path="conversations"
              element={
                <RequirePermission code="conversation:read">
                  <ConversationList />
                </RequirePermission>
              }
            />
            <Route
              path="conversations/:id"
              element={
                <RequirePermission code="conversation:read">
                  <ConversationDetail />
                </RequirePermission>
              }
            />
            <Route path="analytics" element={<AnalyticsUsage />} />
            <Route path="analytics/costs" element={<AnalyticsCosts />} />
            <Route path="analytics/evaluation" element={<AnalyticsEvaluation />} />
            <Route
              path="system/users"
              element={
                <RequirePermission code="user:read">
                  <SystemUsers />
                </RequirePermission>
              }
            />
            <Route
              path="system/roles"
              element={
                <RequirePermission code="role:read">
                  <SystemRoles />
                </RequirePermission>
              }
            />
            <Route
              path="system/permissions"
              element={
                <RequirePermission code="permission:read">
                  <SystemPermissions />
                </RequirePermission>
              }
            />
            <Route
              path="system/api-keys"
              element={
                <RequirePermission code="apikey:read">
                  <SystemApiKeys />
                </RequirePermission>
              }
            />
            <Route
              path="system/audit"
              element={
                <RequirePermission code="audit:read">
                  <SystemAudit />
                </RequirePermission>
              }
            />
            <Route
              path="system/alerts"
              element={
                <RequirePermission code="alert:read">
                  <SystemAlerts />
                </RequirePermission>
              }
            />
            <Route
              path="system/settings"
              element={
                <RequirePermission code="system:read">
                  <SystemSettings />
                </RequirePermission>
              }
            />
            <Route path="*" element={<NotFound />} />
          </Route>
          <Route path="*" element={<NotFound />} />
        </Routes>
      </Suspense>
    </BrowserRouter>
  );
}

export default App;
