import { useState, useEffect, useCallback } from 'react';
import { useNavigate } from 'react-router-dom';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Bot, User, Lock, RefreshCw } from 'lucide-react';
import { apiAuthService } from '@/services/api/auth';
import { apiSystemService } from '@/services/api/system';
import { loginSchema } from '@/lib/schemas';
import { zodResolver } from '@hookform/resolvers/zod';
import { useForm } from 'react-hook-form';
import type { z } from 'zod';

type LoginFormValues = z.infer<typeof loginSchema>;

export default function Login() {
  const navigate = useNavigate();
  const [captchaKey, setCaptchaKey] = useState('');
  const [captchaImage, setCaptchaImage] = useState('');
  const [loading, setLoading] = useState(false);
  const [captchaLoading, setCaptchaLoading] = useState(false);
  const [error, setError] = useState('');
  const [siteName, setSiteName] = useState('智链 Agent');
  const {
    register,
    handleSubmit: submitForm,
    setValue,
    formState: { errors },
  } = useForm<LoginFormValues>({
    resolver: zodResolver(loginSchema),
    defaultValues: { username: '', password: '', captcha_code: '' },
  });

  const loadCaptcha = useCallback(async () => {
    setCaptchaLoading(true);
    setValue('captcha_code', '');
    try {
      const data = await apiAuthService.getCaptcha();
      setCaptchaKey(data.key);
      setCaptchaImage(data.image);
    } catch {
      // ignore
    } finally {
      setCaptchaLoading(false);
    }
  }, [setValue]);

  useEffect(() => {
    // 已登录则直接跳转
    if (apiAuthService.isLoggedIn()) {
      navigate('/', { replace: true });
      return;
    }
    loadCaptcha();
    void apiSystemService
      .getPublicSettings()
      .then((value) => {
        setSiteName(value.site_name);
        document.documentElement.dataset.siteName = value.site_name;
      })
      .catch(() => undefined);
  }, [loadCaptcha, navigate]);

  const handleSubmit = async (values: LoginFormValues) => {
    setError('');
    setLoading(true);
    try {
      await apiAuthService.login({
        username: values.username,
        password: values.password,
        captcha_key: captchaKey,
        captcha_code: values.captcha_code,
      });
      navigate('/', { replace: true });
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : '登录失败';
      setError(msg);
      loadCaptcha();
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center bg-gradient-to-br from-blue-50 via-white to-purple-50 p-4">
      <div className="w-full max-w-md">
        <div className="text-center mb-8">
          <div className="inline-flex items-center justify-center w-16 h-16 bg-gradient-to-br from-blue-500 to-purple-600 rounded-2xl shadow-lg mb-4">
            <Bot className="w-10 h-10 text-white" />
          </div>
          <h1 className="text-3xl font-bold text-gray-900">{siteName}</h1>
          <p className="text-gray-500 mt-2">企业级智能Agent管理平台</p>
        </div>

        <Card className="shadow-xl">
          <CardHeader>
            <CardTitle>登录</CardTitle>
            <CardDescription>使用您的账户登录平台</CardDescription>
          </CardHeader>
          <CardContent>
            <form onSubmit={submitForm(handleSubmit)} className="space-y-4">
              <div className="space-y-2">
                <Label htmlFor="username">用户名</Label>
                <div className="relative">
                  <User className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-gray-400" />
                  <Input
                    id="username"
                    type="text"
                    placeholder="请输入用户名"
                    {...register('username')}
                    className="pl-10"
                    disabled={loading}
                    autoComplete="username"
                  />
                </div>
                {errors.username?.message && (
                  <p role="alert" className="text-sm text-destructive">
                    {errors.username.message}
                  </p>
                )}
              </div>

              <div className="space-y-2">
                <Label htmlFor="password">密码</Label>
                <div className="relative">
                  <Lock className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-gray-400" />
                  <Input
                    id="password"
                    type="password"
                    placeholder="请输入密码"
                    {...register('password')}
                    className="pl-10"
                    disabled={loading}
                    autoComplete="current-password"
                  />
                </div>
                {errors.password?.message && (
                  <p role="alert" className="text-sm text-destructive">
                    {errors.password.message}
                  </p>
                )}
              </div>

              <div className="space-y-2">
                <Label htmlFor="captcha">验证码</Label>
                <div className="flex gap-2">
                  <Input
                    id="captcha"
                    type="text"
                    placeholder="请输入验证码"
                    {...register('captcha_code')}
                    maxLength={4}
                    className="flex-1"
                    disabled={loading}
                    autoComplete="off"
                  />
                  <div
                    className={[
                      'w-28 h-10 bg-gradient-to-r from-blue-100 to-purple-100 rounded-md flex items-center',
                      'justify-center cursor-pointer select-none border-2 border-gray-200 hover:border-gray-300 transition-colors overflow-hidden',
                    ].join(' ')}
                    onClick={loadCaptcha}
                    title="点击刷新验证码"
                  >
                    {captchaLoading ? (
                      <RefreshCw className="h-4 w-4 animate-spin text-gray-400" />
                    ) : captchaImage ? (
                      <img
                        src={captchaImage}
                        alt="验证码"
                        className="h-full w-full object-contain"
                      />
                    ) : (
                      <RefreshCw className="h-4 w-4 text-gray-400" />
                    )}
                  </div>
                  <Button
                    type="button"
                    variant="outline"
                    size="icon"
                    onClick={loadCaptcha}
                    disabled={loading || captchaLoading}
                    title="刷新验证码"
                  >
                    <RefreshCw className={`h-4 w-4 ${captchaLoading ? 'animate-spin' : ''}`} />
                  </Button>
                </div>
                <p className="text-xs text-gray-500">点击验证码图片可刷新</p>
                {errors.captcha_code?.message && (
                  <p role="alert" className="text-sm text-destructive">
                    {errors.captcha_code.message}
                  </p>
                )}
              </div>

              {error && (
                <div className="p-3 bg-red-50 border border-red-200 rounded-md">
                  <p className="text-sm text-red-600">{error}</p>
                </div>
              )}

              <Button type="submit" className="w-full" disabled={loading}>
                {loading ? '登录中...' : '登录'}
              </Button>
            </form>
          </CardContent>
        </Card>

        <p className="text-center text-sm text-gray-500 mt-8">
          © 2025 智链 Agent. All rights reserved.
        </p>
      </div>
    </div>
  );
}
