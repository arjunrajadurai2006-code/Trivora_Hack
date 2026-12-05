/** @type {import('next').NextConfig} */
const backendBaseUrl = (process.env.BACKEND_API_URL || 'http://127.0.0.1:8000').replace(/\/$/, '');

const nextConfig = {
  eslint: {
    ignoreDuringBuilds: true,
  },
  images: { unoptimized: true },
  // Terser (the default minifier in Next 13) corrupts a template literal in
  // node_modules/@radix-ui/react-progress, producing "missing ) after
  // argument list" during page-data collection. SWC minification avoids it.
  swcMinify: true,
  async rewrites() {
    return [
      {
        source: '/api/:path*',
        destination: `${backendBaseUrl}/api/:path*`,
      },
    ];
  },
};

module.exports = nextConfig;
