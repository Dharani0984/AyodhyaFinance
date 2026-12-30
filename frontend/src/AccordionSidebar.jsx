import React, {useEffect, useLayoutEffect, useMemo, useRef, useState} from 'react';
import {Activity, Archive, ArrowLeftRight, BadgeIndianRupee, Banknote, Bell, BookOpen, BriefcaseBusiness, Building2, CalendarDays, Check, ChevronDown, Circle, ClipboardCheck, ClipboardList, CreditCard, FileClock, FileText, FolderKanban, Gauge, GitBranch, Home, Landmark, ListChecks, LockKeyhole, MapPin, Menu, Package, PanelLeftClose, PanelLeftOpen, Search, Settings, ShieldCheck, Users, Workflow, AlertTriangle, RotateCcw, CircleDot} from 'lucide-react';

const iconMap = {dashboard: Gauge, register: ClipboardList, access: ShieldCheck, checklist: ListChecks,
  products: Package, workflow: Workflow, policies: BookOpen, organization: Users, calendar: CalendarDays,
  audit: FileClock, application_stage: BriefcaseBusiness, applications: FolderKanban, leads: Users,
  masters: Archive, reports: Activity, governance: ShieldCheck, settings: Settings, branches: Building2,
  employees: Users, charges: BadgeIndianRupee, documents: FileText, vendors: Building2, banks: Landmark,
  lenders: CreditCard, geography: MapPin, reason_codes: ClipboardCheck, holidays: CalendarDays,
  lock: LockKeyhole, completed: Check, current: CircleDot, query: AlertTriangle, rework: RotateCcw,
  collapse: PanelLeftClose, expand: PanelLeftOpen,
  steps: Circle, nav: Menu, search: Search, notifications: Bell, home: Home, history: ArrowLeftRight,
  fees: Banknote, stage: GitBranch, status: Circle};

export function SidebarIcon({name = 'register', size = 18, ...props}) {
  const Icon = iconMap[name] || ClipboardList;
  return <Icon size={size} strokeWidth={1.8} aria-hidden="true" {...props}/>;
}

function canShow(item, permissions) {
  if (item.visible === false) return false;
  if (item.permission && !permissions?.includes('*') && !permissions?.includes(item.permission)) return false;
  if (item.permissions && !permissions?.includes('*') && !item.permissions.some(value => permissions?.includes(value))) return false;
  return true;
}

function stateIcon(status, locked) {
  if (locked || status === 'locked') return 'lock';
  if (status === 'Completed' || status === 'completed') return 'completed';
  if (status === 'In Progress' || status === 'current') return 'current';
  if (status === 'Query Raised') return 'query';
  if (status === 'Rework') return 'rework';
  return 'status';
}

/** One-open-at-a-time navigation tree for the application shell and case workflow. */
export default function AccordionSidebar({items = [], collapsed = false, ariaLabel = 'Navigation',
  permissions = [], activeId, defaultOpenId, onNavigate, onToggleCollapsed, mobileOpen = false,
  onCloseMobile, className = ''}) {
  const visibleItems = useMemo(() => items.filter(item => canShow(item, permissions)).map(item => ({
    ...item, children: (item.children || []).filter(child => canShow(child, permissions))
  })).filter(item=>item.children.length>0||item.onSelect||item.href), [items, permissions]);
  const routeParent = visibleItems.find(item => item.id === activeId || item.children.some(child => child.id === activeId))?.id;
  const [openId, setOpenId] = useState(routeParent || defaultOpenId || null);
  const [flyoutId, setFlyoutId] = useState(null);
  const rootRef = useRef(null);
  const buttonRefs = useRef(new Map());
  const focusAfterOpen = useRef(null);
  useEffect(() => { if (routeParent) setOpenId(routeParent); else if (defaultOpenId) setOpenId(defaultOpenId); }, [routeParent, defaultOpenId]);
  useEffect(() => { if (!collapsed) setFlyoutId(null); }, [collapsed]);
  useLayoutEffect(() => {
    if (!focusAfterOpen.current) return;
    buttonRefs.current.get(focusAfterOpen.current)?.focus();
    focusAfterOpen.current = null;
  }, [openId, flyoutId, collapsed]);
  useEffect(() => {
    if (!flyoutId) return undefined;
    const close = event => {
      if (event.type === 'keydown' && event.key === 'Escape') {
        if (rootRef.current?.contains(document.activeElement)) buttonRefs.current.get(flyoutId)?.focus();
        setFlyoutId(null);
      }
      if (event.type === 'pointerdown' && !rootRef.current?.contains(event.target)) setFlyoutId(null);
    };
    document.addEventListener('keydown', close);
    document.addEventListener('pointerdown', close);
    return () => { document.removeEventListener('keydown', close); document.removeEventListener('pointerdown', close); };
  }, [flyoutId]);
  useEffect(() => {
    if (!mobileOpen) return undefined;
    const close = event => { if (event.key === 'Escape') onCloseMobile?.(); };
    document.addEventListener('keydown', close);
    return () => document.removeEventListener('keydown', close);
  }, [mobileOpen, onCloseMobile]);

  const navigate = item => {
    if (item.disabled || item.locked) return;
    if(item.onSelect?.()===false)return;
    onNavigate?.(item);
    setFlyoutId(null);
    onCloseMobile?.();
  };
  const toggle = item => {
    if (!item.children.length) { navigate(item); return; }
    if (collapsed) setFlyoutId(current => current === item.id ? null : item.id);
    else setOpenId(current => current === item.id ? null : item.id);
    item.onToggle?.();
  };
  const focusAt = (list, current, delta) => {
    if (!list.length) return;
    const index = list.indexOf(current);
    const next = list[index < 0 ? (delta > 0 ? 0 : list.length - 1) : (index + delta + list.length) % list.length];
    buttonRefs.current.get(next)?.focus();
  };
  const enabledChildren = item => item.children.filter(child => !child.disabled && !child.locked);
  const visibleFocusable = visibleItems.flatMap(item => [
    ...(!item.disabled ? [item.id] : []),
    ...((collapsed ? flyoutId : openId) === item.id ? enabledChildren(item).map(child => child.id) : [])
  ]);
  const flyoutItem = collapsed ? visibleItems.find(item => item.id === flyoutId) : null;
  const flyoutAnchor = flyoutItem ? buttonRefs.current.get(flyoutItem.id)?.getBoundingClientRect() : null;
  const navBounds = flyoutItem ? rootRef.current?.getBoundingClientRect() : null;
  const navTop = Math.max(0, navBounds?.top || 0);
  const flyoutOffset = Math.max(6, (flyoutAnchor?.top || 0) - (navBounds?.top || 0));
  const flyoutTop = `clamp(6px, ${flyoutOffset}px, max(6px, calc(100dvh - ${navTop + 240}px)))`;
  const handleKey = (event, item, isChild = false) => {
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault(); focusAt(visibleFocusable, item.id, event.key === 'ArrowDown' ? 1 : -1);
    } else if (event.key === 'ArrowRight' && item.children?.length) {
      event.preventDefault();
      const firstChild = enabledChildren(item)[0]?.id;
      const expanded = (collapsed ? flyoutId : openId) === item.id;
      if (expanded) { if (firstChild) buttonRefs.current.get(firstChild)?.focus(); }
      else {
        focusAfterOpen.current = firstChild || null;
        if (collapsed) setFlyoutId(item.id); else setOpenId(item.id);
      }
    } else if (event.key === 'ArrowLeft') {
      event.preventDefault();
      if (isChild) { if (collapsed) setFlyoutId(null); else setOpenId(null); buttonRefs.current.get(item.parentId)?.focus(); }
      else if (collapsed) setFlyoutId(null); else setOpenId(null);
    } else if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault(); isChild ? navigate(item) : toggle(item);
    }
  };
  const renderChild = (child, parent, flyout = false) => {
    const disabled = child.disabled || child.locked;
    const disabledReason = disabled ? (child.disabledReason || 'Complete the required earlier steps before opening this step.') : '';
    const current = activeId ? child.id === activeId : child.active;
    return <button ref={element => buttonRefs.current.set(child.id, element)} key={child.id} type="button"
      className={`accordion-child ${current ? 'active' : ''} ${child.status ? `state-${String(child.status).toLowerCase().replaceAll(' ', '-')}` : ''} ${disabled ? 'locked' : ''}`}
      aria-current={current ? 'page' : undefined} aria-disabled={disabled || undefined} disabled={disabled}
      aria-label={disabled ? `${child.label}. ${disabledReason}` : undefined}
      title={disabled ? disabledReason : child.label} onClick={() => navigate(child)} onKeyDown={event => handleKey(event, {...child, parentId: parent.id}, true)}>
      <SidebarIcon name={child.icon || stateIcon(child.status, disabled)} size={15}/><span>{child.label}</span>{disabled ? <small>{disabledReason}</small> : child.meta && <small>{child.meta}</small>}
    </button>;
  };
  return <nav ref={rootRef} className={`accordion-sidebar ${collapsed ? 'is-collapsed' : ''} ${mobileOpen ? 'is-drawer-open' : ''} ${className}`} aria-label={ariaLabel}>
    <div className="accordion-sidebar-head">
      {onCloseMobile && <button type="button" className="mobile-drawer-close" aria-label="Close navigation" onClick={onCloseMobile}><SidebarIcon name="nav"/></button>}
      {onToggleCollapsed && <button type="button" className="accordion-collapse-toggle sidebar-collapse-toggle" aria-label={collapsed ? 'Expand navigation' : 'Collapse navigation'} aria-expanded={!collapsed} title={collapsed ? 'Expand navigation' : 'Collapse navigation'} onClick={onToggleCollapsed}><SidebarIcon name={collapsed ? 'expand' : 'collapse'} size={18}/><span>{collapsed ? 'Expand' : 'Collapse'} menu</span></button>}
    </div>
    <div className="accordion-sidebar-scroll">
      {visibleItems.map((item, index) => {
        const expanded = collapsed ? flyoutId === item.id : openId === item.id;
        const current = item.id === activeId || item.active || item.children.some(child => child.id === activeId || child.active);
        const disabled = item.disabled;
        return <div className={`accordion-item ${expanded ? 'expanded' : ''} ${current ? 'active-parent' : ''} ${item.status === 'locked' ? 'stage-locked' : ''}`} key={item.id}>
          <button ref={element => buttonRefs.current.set(item.id, element)} type="button" className="accordion-main" title={collapsed ? item.label : undefined}
            aria-label={item.label} aria-expanded={item.children.length ? expanded : undefined} aria-current={item.id === activeId ? 'page' : item.status === 'current' ? 'step' : undefined}
            aria-disabled={disabled || undefined} disabled={disabled} onClick={() => toggle(item)} onKeyDown={event => handleKey(event, item)}>
            {item.number && <span className={`accordion-number ${item.status || ''}`}>{item.status === 'completed' ? '✓' : item.number}</span>}
            {!item.number && <SidebarIcon name={item.icon} size={18}/>}
            <span className="accordion-main-label">{item.label}</span>
            {item.status === 'locked' && <SidebarIcon name="lock" size={14} className="accordion-lock"/>}
            {item.children.length > 0 && <ChevronDown className={`accordion-chevron ${expanded ? 'rotated' : ''}`} size={15} aria-hidden="true"/>}
          </button>
          {item.children.length > 0 && !collapsed && <div className="accordion-subitems" aria-hidden={!expanded} inert={!expanded}><div className="accordion-subitems-inner">{item.children.map(child => renderChild(child, item))}</div></div>}
        </div>;
      })}
    </div>
    {flyoutItem && <div className="accordion-flyout" role="group" aria-label={`${flyoutItem.label} options`}
      style={{'--flyout-top':flyoutTop,top:'var(--flyout-top)',maxHeight:`max(0px, calc(100dvh - ${navTop + 6}px - var(--flyout-top)))`,left:'calc(100% + 7px)'}}>
      <strong>{flyoutItem.label}</strong>{flyoutItem.children.map(child => renderChild(child, flyoutItem, true))}
    </div>}
  </nav>;
}
