/**
 * Authenticated shell: sidebar, header, idle timeout, synthetic-data banner.
 *
 * The idle timeout lives here rather than per-route, so it covers every
 * authenticated screen. An unattended analyst console is an open alert
 * queue with named customer data on it.
 *
 * The synthetic-data banner is deliberately persistent and not
 * dismissible. Anyone looking at this deployment should be unable to
 * mistake fabricated data for real records — a screenshot taken from a
 * demo and shown without that context is exactly the sort of confusion
 * worth designing out.
 */

import {
  AuditOutlined,
  BellOutlined,
  DashboardOutlined,
  ExperimentOutlined,
  FileProtectOutlined,
  FileSearchOutlined,
  GithubOutlined,
  KeyOutlined,
  LinkedinOutlined,
  LogoutOutlined,
  MenuFoldOutlined,
  MenuUnfoldOutlined,
  MoonOutlined,
  SafetyCertificateOutlined,
  SunOutlined,
  TeamOutlined,
  ThunderboltOutlined,
  WarningOutlined,
} from "@ant-design/icons";
import {
  Alert,
  Avatar,
  Badge,
  Button,
  Dropdown,
  Layout,
  Menu,
  Modal,
  Space,
  Tag,
  Tooltip,
  Typography,
} from "antd";
import { useCallback, useMemo, useState, type ReactNode } from "react";
import { Link, Outlet, useLocation, useNavigate } from "react-router-dom";

import { useThemeMode } from "@/app/providers/ThemeProvider";
import { useAuth } from "@/features/auth/AuthProvider";
import { useServiceMeta } from "@/shared/api/meta.queries";
import { useIdleTimer } from "@/shared/hooks/useIdleTimer";
import { paths } from "@/shared/config/paths";
import { branding, features, session } from "@/shared/config/environment";
import { humanise } from "@/shared/utils/format";

const { Header, Sider, Content, Footer } = Layout;

export function AppShell(): ReactNode {
  const [isCollapsed, setIsCollapsed] = useState(false);
  const [isIdleWarningOpen, setIsIdleWarningOpen] = useState(false);
  const { user, logout, can } = useAuth();
  const { mode, toggle } = useThemeMode();
  const location = useLocation();
  const navigate = useNavigate();
  const { data: meta } = useServiceMeta();

  const handleLogout = useCallback(async () => {
    await logout();
    navigate(paths.login, { replace: true });
  }, [logout, navigate]);

  // Warn before signing out, so an analyst mid-disposition can stay.
  // Dropping their unsaved rationale without warning would be the kind of
  // small cruelty that makes a tool unpleasant to use all day.
  useIdleTimer({
    timeoutMs: session.idleTimeoutMs,
    warningMs: session.idleWarningMs,
    onWarning: () => {
      setIsIdleWarningOpen(true);
    },
    onTimeout: () => {
      setIsIdleWarningOpen(false);
      void handleLogout();
    },
  });

  const menuItems = useMemo(() => {
    const items: { key: string; icon: ReactNode; label: ReactNode }[] = [
      {
        key: paths.dashboard,
        icon: <DashboardOutlined />,
        label: <Link to={paths.dashboard}>Dashboard</Link>,
      },
      {
        key: paths.alerts,
        icon: <WarningOutlined />,
        label: <Link to={paths.alerts}>Alert queue</Link>,
      },
      {
        key: paths.rules,
        icon: <SafetyCertificateOutlined />,
        label: <Link to={paths.rules}>Rule catalogue</Link>,
      },
      {
        key: paths.watchlists,
        icon: <FileSearchOutlined />,
        label: <Link to={paths.watchlists}>Watchlists</Link>,
      },
      {
        key: paths.filings,
        icon: <FileProtectOutlined />,
        label: <Link to={paths.filings}>Filings</Link>,
      },
      {
        key: paths.screening,
        icon: <ThunderboltOutlined />,
        label: <Link to={paths.screening}>Screen a batch</Link>,
      },
    ];
    // Rendered only for roles that can use it. The API enforces the same
    // rule, so hiding it is a courtesy rather than the control.
    if (features.auditExplorer && can("supervisor")) {
      items.push({
        key: paths.audit,
        icon: <AuditOutlined />,
        label: <Link to={paths.audit}>Audit trail</Link>,
      });
    }
    if (can("compliance_officer")) {
      items.push({
        key: paths.notifications,
        icon: <BellOutlined />,
        label: <Link to={paths.notifications}>Notifications</Link>,
      });
    }
    if (can("admin")) {
      items.push({
        key: paths.users,
        icon: <TeamOutlined />,
        label: <Link to={paths.users}>Users and roles</Link>,
      });
    }
    if (features.demoRunner) {
      items.push({
        key: paths.demo,
        icon: <ExperimentOutlined />,
        label: <Link to={paths.demo}>Synthetic run</Link>,
      });
    }
    return items;
  }, [can]);

  // Longest matching prefix, so /alerts/ALT123 still highlights "Alert queue".
  const selectedKey = useMemo(() => {
    const matches = menuItems
      .map((item) => item.key)
      .filter((key) => key !== "/" && location.pathname.startsWith(key));
    return matches.sort((a, b) => b.length - a.length)[0] ?? paths.dashboard;
  }, [location.pathname, menuItems]);

  const orgName = meta?.branding.org_name ?? branding.orgName;
  const regulator = meta?.branding.regulator_name ?? "";

  return (
    <Layout className="min-h-screen">
      <a href="#main-content" className="skip-link">
        Skip to main content
      </a>

      <Sider
        collapsible
        collapsed={isCollapsed}
        onCollapse={setIsCollapsed}
        trigger={null}
        width={236}
        theme={mode === "dark" ? "dark" : "light"}
        className="border-r border-hairline"
      >
        <div className="flex h-16 items-center gap-3 px-4">
          <Avatar
            shape="square"
            size={34}
            style={{ background: "var(--brand-primary)", fontWeight: 700 }}
          >
            {branding.logoGlyph}
          </Avatar>
          {!isCollapsed ? (
            <div className="min-w-0">
              <div className="truncate font-semibold leading-tight">{branding.appShortName}</div>
              <div className="truncate text-xs text-slate">{orgName}</div>
            </div>
          ) : null}
        </div>

        <Menu
          mode="inline"
          theme={mode === "dark" ? "dark" : "light"}
          selectedKeys={[selectedKey]}
          items={menuItems}
          style={{ borderInlineEnd: "none" }}
        />
      </Sider>

      <Layout>
        <Header
          className="flex h-16 items-center justify-between border-b border-hairline px-4"
          style={{ background: "var(--bg-panel)", paddingInline: 16 }}
        >
          <Space size="middle">
            <Button
              type="text"
              aria-label={isCollapsed ? "Expand navigation" : "Collapse navigation"}
              icon={isCollapsed ? <MenuUnfoldOutlined /> : <MenuFoldOutlined />}
              onClick={() => {
                setIsCollapsed((value) => !value);
              }}
            />
            {regulator !== "" ? (
              <Tag color="blue" style={{ margin: 0 }}>
                {meta?.branding.jurisdiction} · {regulator}
              </Tag>
            ) : null}
          </Space>

          <Space size="middle">
            {/* Whether the narrative layer is reachable, surfaced in the
                chrome. An analyst seeing a template narrative should be
                able to tell at a glance whether that is expected. */}
            {meta !== undefined ? (
              <Tooltip
                title={
                  meta.capabilities.llm_enabled
                    ? "The narrative layer is enabled. Alerts and evidence are produced deterministically regardless."
                    : "The narrative layer is off. Alerts are unaffected; narratives are built from rule evidence."
                }
              >
                <Badge
                  status={meta.capabilities.llm_enabled ? "success" : "default"}
                  text={<span className="text-xs text-slate">Narrative layer</span>}
                />
              </Tooltip>
            ) : null}

            <Tooltip title={mode === "dark" ? "Switch to light" : "Switch to dark"}>
              <Button
                type="text"
                aria-label="Toggle colour theme"
                icon={mode === "dark" ? <SunOutlined /> : <MoonOutlined />}
                onClick={toggle}
              />
            </Tooltip>

            <Dropdown
              menu={{
                items: [
                  {
                    key: "identity",
                    label: (
                      <div className="py-1">
                        <div className="font-medium">{user?.full_name}</div>
                        <div className="text-xs text-slate">{user?.email}</div>
                      </div>
                    ),
                    disabled: true,
                  },
                  { type: "divider" },
                  {
                    key: "change-password",
                    icon: <KeyOutlined />,
                    label: "Change password",
                    onClick: () => {
                      navigate(paths.changePassword);
                    },
                  },
                  {
                    key: "logout",
                    icon: <LogoutOutlined />,
                    label: "Sign out",
                    onClick: () => {
                      void handleLogout();
                    },
                  },
                ],
              }}
            >
              <Button type="text" className="flex items-center gap-2">
                <Avatar size={26} style={{ background: "var(--brand-accent)" }}>
                  {user?.full_name.charAt(0).toUpperCase()}
                </Avatar>
                <span className="hidden text-sm sm:inline">{humanise(user?.role)}</span>
              </Button>
            </Dropdown>
          </Space>
        </Header>

        <Content id="main-content" className="p-4 sm:p-6">
          {features.showSyntheticDataBanner ? (
            <Alert
              type="info"
              showIcon
              className="mb-4"
              message="Synthetic data"
              description="Every customer, account and transaction in this deployment is fabricated, generated from a fixed seed. No real records are used anywhere."
            />
          ) : null}

          <Outlet />
        </Content>

        <Footer
          className="border-t border-hairline text-center text-xs text-slate"
          style={{ background: "transparent", padding: "16px 24px" }}
        >
          <Space split="·" wrap>
            <span>
              {branding.appName} · {branding.tagline}
            </span>
            <Typography.Link href={branding.githubUrl} target="_blank" rel="noreferrer noopener">
              <GithubOutlined /> {branding.authorName}
            </Typography.Link>
            <Typography.Link href={branding.linkedinUrl} target="_blank" rel="noreferrer noopener">
              <LinkedinOutlined /> LinkedIn
            </Typography.Link>
          </Space>
        </Footer>
      </Layout>

      <Modal
        open={isIdleWarningOpen}
        title="Still there?"
        okText="Keep me signed in"
        cancelText="Sign out now"
        onOk={() => {
          setIsIdleWarningOpen(false);
        }}
        onCancel={() => {
          setIsIdleWarningOpen(false);
          void handleLogout();
        }}
      >
        <p>
          You will be signed out shortly because of inactivity. Any unsaved rationale on an open
          case will be lost.
        </p>
      </Modal>
    </Layout>
  );
}
