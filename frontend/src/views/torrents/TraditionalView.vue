<template>
  <div class="traditional-page">
    <!-- 工具栏 -->
    <div class="traditional-toolbar">
      <!-- 左侧操作区 -->
      <div class="toolbar-left">
        <el-button
          class="filter-toggle-btn"
          type="text"
          icon="el-icon-s-fold"
          @click="toggleFilterPanel"
          :title="$t('torrent.list.filters.toggle')"
        />
        <div class="tool-divider"></div>
        <el-button
          type="text"
          size="small"
          :disabled="multipleSelection.length === 0"
          @click="handleBatchStart"
        >
          <i class="el-icon-video-play"></i> {{ $t('torrent.list.toolbar.start') }}
        </el-button>
        <el-button
          type="text"
          size="small"
          :disabled="multipleSelection.length === 0"
          @click="handleBatchPause"
        >
          <i class="el-icon-video-pause"></i> {{ $t('torrent.list.toolbar.pause') }}
        </el-button>
        <el-dropdown
          @command="handleBatchDeleteByLevelCommand"
          trigger="click"
          :hide-on-click="true"
          :append-to-body="true"
        >
          <el-button
            type="text"
            size="small"
            class="danger"
            :disabled="multipleSelection.length === 0"
          >
            <i class="el-icon-delete"></i> {{ $t('torrent.list.toolbar.delete') }}<i class="el-icon-arrow-down el-icon--right"></i>
          </el-button>
          <el-dropdown-menu slot="dropdown" class="delete-level-menu">
            <el-dropdown-item command="4">
              <LucideIcon class="menu-icon" name="tag" :size="14" />{{ $t('torrent.list.deleteMenu.level4') }}
            </el-dropdown-item>
            <el-dropdown-item v-if="level3Available" command="3">
              <LucideIcon class="menu-icon" name="trash-2" :size="14" />{{ $t('torrent.list.deleteMenu.level3') }}
            </el-dropdown-item>
            <el-dropdown-item command="2">
              <LucideIcon class="menu-icon" name="trash" :size="14" />{{ $t('torrent.list.deleteMenu.level2') }}
            </el-dropdown-item>
            <el-dropdown-item command="1" divided>
              <LucideIcon class="menu-icon danger" name="alert-triangle" :size="14" />{{ $t('torrent.list.deleteMenu.level1') }}
            </el-dropdown-item>
          </el-dropdown-menu>
        </el-dropdown>
        <div class="tool-divider"></div>
        <el-button
          type="text"
          size="small"
          :disabled="multipleSelection.length === 0"
          @click="handleBatchRecheck"
        >
          <i class="el-icon-refresh"></i> {{ $t('torrent.list.toolbar.recheck') }}
        </el-button>
        <div class="selection-info" :class="{visible: multipleSelection.length > 0}">
          {{ $t('torrent.list.selectedPrefix') }} <span class="count">{{ multipleSelection.length }}</span> {{ $t('torrent.list.selectedSuffix') }}
        </div>
      </div>

      <!-- 中间搜索区 -->
      <div class="toolbar-center">
        <el-input
          v-model="listQuery.name_like"
          :placeholder="$t('torrent.list.searchPlaceholder')"
          prefix-icon="el-icon-search"
          size="small"
          clearable
          class="search-input"
          @input="debouncedSearch"
          @keyup.enter.native="handleFilter"
        />
        <el-button
          type="text"
          size="small"
          icon="el-icon-refresh"
          class="manual-refresh-btn"
          :loading="listLoading"
          @click="handleManualRefresh"
          :title="$t('torrent.list.refresh')"
        >
          {{ $t('torrent.list.refresh') }}
        </el-button>
        <el-button
          type="text"
          size="small"
          icon="el-icon-search"
          @click="openAdvancedSearch"
        >
          {{ $t('torrent.list.advancedSearch') }}
        </el-button>
        <label
          class="duplicate-search-switch"
          :class="{'is-active': showingDuplicates}"
        >
          <el-switch
            v-model="showingDuplicates"
            active-color="var(--color-success, #10b981)"
            inactive-color="var(--color-border-secondary, #c0c4cc)"
            :aria-label="$t('torrent.list.duplicateSwitch')"
            @change="handleDuplicateSearchToggle"
          />
          <span>{{ $t('torrent.list.duplicateSwitch') }}</span>
        </label>
      </div>

      <!-- 右侧操作区 -->
      <div class="toolbar-right">
        <el-button
          type="primary"
          size="small"
          icon="el-icon-plus"
          @click="showAddDialog = true"
        >
          {{ $t('torrent.list.toolbar.addShort') }}
        </el-button>
        <el-button
          type="text"
          size="small"
          icon="el-icon-setting"
          @click="openColumnSettings"
          :title="$t('torrent.list.toolbar.columns')"
        ></el-button>
        <div class="tool-divider"></div>
        <div class="view-switcher">
          <el-button
            type="text"
            size="small"
            :class="{active: viewModeModule.currentMode === 'list'}"
            @click="switchViewMode('list')"
            :title="$t('torrent.list.view.list')"
          >
            <i class="el-icon-s-grid"></i>
          </el-button>
          <el-button
            type="text"
            size="small"
            :class="{active: viewModeModule.currentMode === 'traditional'}"
            @click="switchViewMode('traditional')"
            :title="$t('torrent.list.view.traditional')"
          >
            <i class="el-icon-menu"></i>
          </el-button>
        </div>
      </div>
    </div>

    <!-- 批量操作行（P0新增，容纳进阶批量操作，避免 toolbar 过挤） -->
    <div class="traditional-batch-ops">
      <el-button
        type="text"
        size="small"
        icon="el-icon-link"
        :disabled="multipleSelection.length === 0"
        @click="handleBatchTracker"
      >{{ $t('torrent.list.toolbar.trackerOps') }}</el-button>
      <el-button
        type="text"
        size="small"
        icon="el-icon-share"
        :disabled="multipleSelection.length === 0"
        @click="handleBatchReannounce"
      >{{ $t('torrent.list.toolbar.reannounce') }}</el-button>
      <el-button
        type="text"
        size="small"
        icon="el-icon-setting"
        @click="showGlobalReplaceDialog = true"
      >{{ $t('torrent.list.toolbar.globalReplace') }}</el-button>
      <div class="tool-divider"></div>
      <el-button
        v-if="seedTransferAvailable"
        type="text"
        size="small"
        icon="el-icon-sort"
        :disabled="multipleSelection.length === 0"
        @click="handleBatchTransfer"
      >{{ $t('torrent.list.toolbar.transfer') }}</el-button>
      <el-button
        type="text"
        size="small"
        icon="el-icon-folder-opened"
        :disabled="multipleSelection.length === 0"
        @click="handleBatchSetLocation"
      >{{ $t('torrent.list.toolbar.setLocation') }}</el-button>
      <el-dropdown trigger="click" @command="handleQuickActionCommand">
        <el-button type="text" size="small" :title="$t('torrent.list.toolbar.quickActions')">
          {{ $t('torrent.list.toolbar.quickActions') }}<i class="el-icon-arrow-down el-icon--right"></i>
        </el-button>
        <el-dropdown-menu slot="dropdown">
          <el-dropdown-item command="inspect-same-content">
            <i class="el-icon-search"></i> {{ $t('torrent.list.quickMenu.sameContent') }}
          </el-dropdown-item>
          <el-dropdown-item command="inspect-single-errors">
            <i class="el-icon-warning-outline"></i> {{ $t('torrent.list.quickMenu.singleError') }}
          </el-dropdown-item>
          <el-dropdown-item command="delete-duplicates">
            <i class="el-icon-delete"></i> {{ $t('torrent.list.quickMenu.deleteDuplicates') }}
          </el-dropdown-item>
        </el-dropdown-menu>
      </el-dropdown>
    </div>
    <el-alert
      v-if="showingSameContent"
      class="same-content-list-alert"
      :title="$t('torrent.list.alert.sameContent')"
      type="warning"
      :closable="false"
      show-icon
    >
      <el-button type="text" size="small" @click="exitSameContentInspection">
        {{ $t('torrent.list.alert.exit') }}
      </el-button>
    </el-alert>
    <el-alert
      v-if="showingSingleErrors"
      class="single-error-list-alert"
      :title="$t('torrent.list.alert.singleError')"
      type="error"
      :closable="false"
      show-icon
    >
      <el-button type="text" size="small" @click="exitSingleErrorInspection">
        {{ $t('torrent.list.alert.exit') }}
      </el-button>
    </el-alert>
    <div class="page-body">
      <!-- 左侧过滤面板 -->
      <aside class="filter-panel" :class="{collapsed: viewModeModule.filterPanelCollapsed}">
        <div class="filter-panel-header">
          <h3>{{ $t('torrent.list.filters.title') }}</h3>
          <el-button
            type="text"
            class="filter-toggle-btn"
            icon="el-icon-d-arrow-left"
            @click="toggleFilterPanel"
            :title="$t('torrent.list.filters.collapse')"
          />
        </div>

        <div class="filter-panel-content">
          <!-- 状态过滤 -->
          <FilterGroup
            :title="$t('torrent.list.column.status')"
            :items="statusFilterItems"
            :active-value="activeStatusFilterValue"
            @select="handleStatusFilter"
          />

          <!-- 下载器过滤 -->
          <FilterGroup
            :title="$t('torrent.list.filters.downloader')"
            :items="downloaderFilterItems"
            :active-value="listQuery.downloader_id"
            @select="handleDownloaderFilter"
          />

          <!-- Tracker 主域名过滤 -->
          <div class="tracker-domain-filter">
            <div class="filter-group-title">{{ $t('torrent.list.filters.trackerDomain') }}</div>
            <AdvancedMultiSelect
              v-model="listQuery.tracker_domain"
              :placeholder="$t('torrent.list.trackerPlaceholder')"
              :options="trackerDomainOptions"
              :allow-create="false"
              :show-mode-toggle="false"
              :virtual-scroll-threshold="100"
              :list-height="240"
              style="width: 100%;"
              @change="handleFilter"
            />
          </div>

          <!-- 分类过滤 -->
          <FilterGroup
            :title="$t('torrent.list.filters.category')"
            :items="categoryFilterItems"
            :active-value="listQuery.category_like"
            @select="handleCategoryFilter"
          />

          <!-- 标签过滤 -->
          <FilterGroup
            :title="$t('torrent.list.filters.tags')"
            :items="tagFilterItems"
            :active-value="listQuery.tags_like"
            @select="handleTagFilter"
          />
        </div>
      </aside>

      <!-- 表格区域 -->
      <div class="table-area">
        <div
          ref="tableContainer"
          class="table-container"
          v-loading.fullscreen.lock="listLoading"
          @scroll="handleTableScroll"
        >
          <table
            class="torrent-table traditional-table"
            :aria-rowcount="sortedList.length + 1"
            :style="{width: tableMinWidth + 'px', minWidth: tableMinWidth + 'px'}"
          >
            <thead>
              <tr>
                <th class="col-checkbox" :style="columnWidthStyle('checkbox')">
                  <el-checkbox
                    :indeterminate="isIndeterminate"
                    v-model="selectAll"
                    @change="handleSelectAll"
                  />
                </th>
                <th class="col-status-icon" :style="columnWidthStyle('statusIcon')"></th>
                <th
                  v-if="getColumnSetting('name').visible"
                  class="col-name"
                  :style="columnWidthStyle('name')"
                  @click="handleSort('name')"
                >
                  {{ $t('torrent.list.column.nameShort') }}
                  <span class="sort-arrow" v-if="listQuery.sort_by === 'name'">
                    {{ listQuery.sort_order === 'asc' ? '▲' : '▼' }}
                  </span>
                  <span
                    class="column-resizer"
                    :title="$t('torrent.list.resizeHint')"
                    @mousedown.stop.prevent="startColumnResize('name', $event)"
                    @dblclick.stop.prevent="handleColumnResizeDblclick('name')"
                    @click.stop
                  ></span>
                </th>
                <th
                  v-if="getColumnSetting('size').visible"
                  class="col-size"
                  :style="columnWidthStyle('size')"
                  @click="handleSort('size')"
                >
                  {{ $t('torrent.list.column.size') }}
                  <span class="sort-arrow" v-if="listQuery.sort_by === 'size'">
                    {{ listQuery.sort_order === 'asc' ? '▲' : '▼' }}
                  </span>
                  <span
                    class="column-resizer"
                    :title="$t('torrent.list.resizeHint')"
                    @mousedown.stop.prevent="startColumnResize('size', $event)"
                    @dblclick.stop.prevent="handleColumnResizeDblclick('size')"
                    @click.stop
                  ></span>
                </th>
                <th
                  v-if="getColumnSetting('auxiliarySeedCount').visible"
                  class="col-auxiliary-seed-count"
                  :style="columnWidthStyle('auxiliarySeedCount')"
                >
                  {{ $t('torrent.list.column.auxiliarySeedCount') }}
                  <span
                    class="column-resizer"
                    :title="$t('torrent.list.resizeHint')"
                    @mousedown.stop.prevent="startColumnResize('auxiliarySeedCount', $event)"
                    @dblclick.stop.prevent="handleColumnResizeDblclick('auxiliarySeedCount')"
                    @click.stop
                  ></span>
                </th>
                <th
                  v-if="getColumnSetting('progress').visible"
                  class="col-progress"
                  :style="columnWidthStyle('progress')"
                >
                  {{ $t('torrent.list.column.progress') }}
                  <span
                    class="column-resizer"
                    :title="$t('torrent.list.resizeHint')"
                    @mousedown.stop.prevent="startColumnResize('progress', $event)"
                    @dblclick.stop.prevent="handleColumnResizeDblclick('progress')"
                    @click.stop
                  ></span>
                </th>
                <th
                  v-if="getColumnSetting('status').visible"
                  class="col-status"
                  :style="columnWidthStyle('status')"
                  @click="handleSort('status')"
                >
                  {{ $t('torrent.list.column.status') }}
                  <span class="sort-arrow" v-if="listQuery.sort_by === 'status'">
                    {{ listQuery.sort_order === 'asc' ? '▲' : '▼' }}
                  </span>
                  <span
                    class="column-resizer"
                    :title="$t('torrent.list.resizeHint')"
                    @mousedown.stop.prevent="startColumnResize('status', $event)"
                    @dblclick.stop.prevent="handleColumnResizeDblclick('status')"
                    @click.stop
                  ></span>
                </th>
                <th
                  v-if="getColumnSetting('download').visible"
                  class="col-downspeed"
                  :style="columnWidthStyle('download')"
                >
                  {{ $t('torrent.list.column.downloadShort') }}
                  <span
                    class="column-resizer"
                    :title="$t('torrent.list.resizeHint')"
                    @mousedown.stop.prevent="startColumnResize('download', $event)"
                    @dblclick.stop.prevent="handleColumnResizeDblclick('download')"
                    @click.stop
                  ></span>
                </th>
                <th
                  v-if="getColumnSetting('upload').visible"
                  class="col-upspeed"
                  :style="columnWidthStyle('upload')"
                >
                  {{ $t('torrent.list.column.uploadShort') }}
                  <span
                    class="column-resizer"
                    :title="$t('torrent.list.resizeHint')"
                    @mousedown.stop.prevent="startColumnResize('upload', $event)"
                    @dblclick.stop.prevent="handleColumnResizeDblclick('upload')"
                    @click.stop
                  ></span>
                </th>
                <th
                  v-if="getColumnSetting('ratio').visible"
                  class="col-ratio"
                  :style="columnWidthStyle('ratio')"
                  @click="handleSort('ratio')"
                >
                  {{ $t('torrent.list.column.ratio') }}
                  <span class="sort-arrow" v-if="listQuery.sort_by === 'ratio'">
                    {{ listQuery.sort_order === 'asc' ? '▲' : '▼' }}
                  </span>
                  <span
                    class="column-resizer"
                    :title="$t('torrent.list.resizeHint')"
                    @mousedown.stop.prevent="startColumnResize('ratio', $event)"
                    @dblclick.stop.prevent="handleColumnResizeDblclick('ratio')"
                    @click.stop
                  ></span>
                </th>
                <th
                  v-if="getColumnSetting('downloader').visible"
                  class="col-downloader"
                  :style="columnWidthStyle('downloader')"
                >
                  {{ $t('torrent.list.column.downloaderShort') }}
                  <span
                    class="column-resizer"
                    :title="$t('torrent.list.resizeHint')"
                    @mousedown.stop.prevent="startColumnResize('downloader', $event)"
                    @dblclick.stop.prevent="handleColumnResizeDblclick('downloader')"
                    @click.stop
                  ></span>
                </th>
                <th
                  v-if="getColumnSetting('category').visible"
                  class="col-category"
                  :style="columnWidthStyle('category')"
                >
                  {{ $t('torrent.list.column.category') }}
                  <span
                    class="column-resizer"
                    :title="$t('torrent.list.resizeHint')"
                    @mousedown.stop.prevent="startColumnResize('category', $event)"
                    @dblclick.stop.prevent="handleColumnResizeDblclick('category')"
                    @click.stop
                  ></span>
                </th>
                <th
                  v-if="getColumnSetting('savePath').visible"
                  class="col-save-path"
                  :style="columnWidthStyle('savePath')"
                >
                  {{ $t('torrent.list.column.savePath') }}
                  <span
                    class="column-resizer"
                    :title="$t('torrent.list.resizeHint')"
                    @mousedown.stop.prevent="startColumnResize('savePath', $event)"
                    @dblclick.stop.prevent="handleColumnResizeDblclick('savePath')"
                    @click.stop
                  ></span>
                </th>
                <th
                  v-if="getColumnSetting('added').visible"
                  class="col-added"
                  :style="columnWidthStyle('added')"
                  @click="handleSort('added_date')"
                >
                  {{ $t('torrent.list.column.addedDate') }}
                  <span class="sort-arrow" v-if="listQuery.sort_by === 'added_date'">
                    {{ listQuery.sort_order === 'asc' ? '▲' : '▼' }}
                  </span>
                  <span
                    class="column-resizer"
                    :title="$t('torrent.list.resizeHint')"
                    @mousedown.stop.prevent="startColumnResize('added', $event)"
                    @dblclick.stop.prevent="handleColumnResizeDblclick('added')"
                    @click.stop
                  ></span>
                </th>
                <th class="col-actions" :style="columnWidthStyle('actions')">
                  {{ $t('torrent.list.column.actions') }}
                  <span
                    class="column-resizer"
                    :title="$t('torrent.list.resizeHint')"
                    @mousedown.stop.prevent="startColumnResize('actions', $event)"
                    @dblclick.stop.prevent="handleColumnResizeDblclick('actions')"
                    @click.stop
                  ></span>
                </th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-if="virtualTopSpacerHeight > 0"
                class="virtual-spacer-row"
                aria-hidden="true"
              >
                <td
                  :colspan="visibleTableColumnCount"
                  :style="{height: `${virtualTopSpacerHeight}px`}"
                ></td>
              </tr>
              <tr
                v-for="(torrent, index) in virtualizedList"
                :key="getTorrentRowKey(torrent)"
                class="torrent-row"
                :class="{selected: isCurrentRow(torrent)}"
                :aria-rowindex="virtualWindow.startIndex + index + 2"
                @click="handleRowClick(torrent)"
              >
                <td class="col-checkbox">
                  <el-checkbox v-model="torrent.checked" @change="handleSelectionChange" @click.native.stop />
                </td>
                <td class="col-status-icon">
                  <div
                    class="status-icon-circle"
                    :class="torrent.status"
                    :title="showTrackerErrorTag(torrent) ? $t('torrent.list.trackerErrorTitle', {status: getStatusText(torrent.status)}) : getStatusText(torrent.status)"
                  >
                    <LucideIcon :name="getStatusIcon(torrent.status)" :size="14" />
                  </div>
                </td>
                <td v-if="getColumnSetting('name').visible" class="col-name">
                  <div class="torrent-name-cell">
                    <el-tooltip
                      ref="torrentErrorTooltips"
                      :disabled="!getTorrentErrorReason(torrent)"
                      :content="getTorrentErrorReason(torrent)"
                      :enterable="false"
                      placement="top"
                    >
                      <span
                        class="torrent-name-text"
                        :title="getTorrentErrorReason(torrent) ? '' : torrent.name"
                      >{{ torrent.name }}</span>
                    </el-tooltip>
                  </div>
                </td>
                <td v-if="getColumnSetting('size').visible" class="col-size">{{ formatFileSize(torrent.size) }}</td>
                <td v-if="getColumnSetting('auxiliarySeedCount').visible" class="col-auxiliary-seed-count">
                  {{ torrent.auxiliarySeedCount || 1 }}
                </td>
                <td v-if="getColumnSetting('progress').visible" class="col-progress">
                  <div class="progress-cell-compact">
                    <div class="progress-bar-wrapper">
                      <div
                        class="progress-bar-fill"
                        :class="torrent.status"
                        :style="{width: `${torrent.progress || 0}%`}"
                      ></div>
                    </div>
                    <span class="progress-text">{{ torrent.progress || 0 }}%</span>
                  </div>
                </td>
                <td v-if="getColumnSetting('status').visible" class="col-status">
                  <span class="status-badge-trad" :class="torrent.status">{{ getStatusText(torrent.status) }}</span>
                  <span
                    v-if="showTrackerErrorTag(torrent)"
                    class="tracker-error-tag"
                    :title="getTorrentErrorReason(torrent)"
                  >{{ $t('torrent.list.trackerError') }}</span>
                </td>
                <td v-if="getColumnSetting('download').visible" class="col-downspeed">
                  <span
                    class="speed-value-mono"
                    :class="getTorrentSpeed(torrent, 'download') ? 'download' : 'zero'"
                  >
                    {{ formatSpeed(getTorrentSpeed(torrent, 'download')) }}
                  </span>
                </td>
                <td v-if="getColumnSetting('upload').visible" class="col-upspeed">
                  <span
                    class="speed-value-mono"
                    :class="getTorrentSpeed(torrent, 'upload') ? 'upload' : 'zero'"
                  >
                    {{ formatSpeed(getTorrentSpeed(torrent, 'upload')) }}
                  </span>
                </td>
                <td v-if="getColumnSetting('ratio').visible" class="col-ratio">
                  <span
                    class="ratio-value-graded"
                    :class="getRatioClass(torrent.ratio)"
                  >
                    {{ formatRatio(torrent.ratio) }}
                  </span>
                </td>
                <td v-if="getColumnSetting('downloader').visible" class="col-downloader">{{ torrent.downloaderName || '-' }}</td>
                <td v-if="getColumnSetting('category').visible" class="col-category">
                  <span v-if="torrent.category" class="category-tag-mini cat">{{ torrent.category }}</span>
                  <span v-if="torrent.tags" class="category-tag-mini tag">{{ torrent.tags }}</span>
                  <span v-if="!torrent.category && !torrent.tags" style="color: var(--color-text-tertiary)">-</span>
                </td>
                <td
                  v-if="getColumnSetting('savePath').visible"
                  class="col-save-path"
                  :title="torrent.savePath || torrent.save_path || ''"
                >{{ torrent.savePath || torrent.save_path || '-' }}</td>
                <td v-if="getColumnSetting('added').visible" class="col-added">{{ formatDate(torrent.addedDate) }}</td>
                <td class="col-actions">
                  <div class="action-buttons-compact">
                    <button
                      class="action-btn-mini"
                      :class="torrent.status === 'paused' ? 'play' : 'pause'"
                      @click.stop="handleTogglePause(torrent)"
                      :title="torrent.status === 'paused' ? $t('torrent.list.toolbar.start') : $t('torrent.list.toolbar.pause')"
                    >
                      <LucideIcon :name="torrent.status === 'paused' ? 'play' : 'pause'" :size="14" />
                    </button>
                    <button
                      class="action-btn-mini recheck"
                      @click.stop="handleRecheck(torrent)"
                      :title="$t('torrent.list.action.recheck')"
                    >
                      <LucideIcon name="refresh-cw" :size="14" />
                    </button>
                    <button
                      class="action-btn-mini location"
                      @click.stop="handleSetLocation(torrent)"
                      :title="$t('torrent.list.action.setLocation')"
                    >
                      <LucideIcon name="folder-open" :size="14" />
                    </button>
                    <el-dropdown
                      @command="(cmd) => handleDeleteByLevelCommand(cmd, torrent)"
                      trigger="click"
                      :hide-on-click="true"
                      :append-to-body="true"
                      @click.native.stop
                    >
                      <button class="action-btn-mini delete" :title="$t('torrent.list.toolbar.delete')">
                        <LucideIcon name="trash" :size="14" />
                      </button>
                      <el-dropdown-menu slot="dropdown">
                        <el-dropdown-item command="4">
                          <LucideIcon class="menu-icon" name="tag" :size="14" />{{ $t('torrent.list.deleteMenu.level4') }}
                        </el-dropdown-item>
                        <el-dropdown-item v-if="level3Available" command="3">
                          <LucideIcon class="menu-icon" name="trash-2" :size="14" />{{ $t('torrent.list.deleteMenu.level3') }}
                        </el-dropdown-item>
                        <el-dropdown-item command="2">
                          <LucideIcon class="menu-icon" name="trash" :size="14" />{{ $t('torrent.list.deleteMenu.level2') }}
                        </el-dropdown-item>
                        <el-dropdown-item command="1" divided>
                          <LucideIcon class="menu-icon danger" name="alert-triangle" :size="14" />{{ $t('torrent.list.deleteMenu.level1') }}
                        </el-dropdown-item>
                      </el-dropdown-menu>
                    </el-dropdown>
                  </div>
                </td>
              </tr>
              <tr
                v-if="virtualBottomSpacerHeight > 0"
                class="virtual-spacer-row"
                aria-hidden="true"
              >
                <td
                  :colspan="visibleTableColumnCount"
                  :style="{height: `${virtualBottomSpacerHeight}px`}"
                ></td>
              </tr>
            </tbody>
          </table>
        </div>

        <!-- 分页 -->
        <div class="table-pagination">
          <div class="pagination-info">
            <PageSizeCombobox
              ref="pageSizeCombobox"
              :append-to-body="true"
              v-model="pageSizeInput"
              :page-size="pageSize"
              :options="pageSizeOptions"
              :expanded="pageSizeDropdownExpanded"
              controls-id="traditional-page-size-options"
              @focus="handlePageSizeFocus"
              @blur="handlePageSizeBlur"
              @toggle="togglePageSizeDropdown"
              @apply="applyPageSizeSelection"
              @select="handlePageSizeSelect"
            />
            <span>{{ $t('torrent.list.pagination.prefix') }} <strong>{{ total }}</strong> {{ $t('torrent.list.pagination.middle') }} <strong>{{ currentPage }}</strong>/<strong>{{ totalPages }}</strong> {{ $t('torrent.list.pagination.suffix') }}</span>
          </div>
          <div class="pagination-controls">
            <el-button
              size="mini"
              :disabled="currentPage <= 1"
              @click="handlePageChange(currentPage - 1)"
            >
              <LucideIcon name="chevron-left" :size="14" />
            </el-button>
            <el-button
              v-for="page in visiblePages"
              :key="page"
              size="mini"
              :class="{active: page === currentPage}"
              @click="handlePageChange(page)"
            >
              {{ page }}
            </el-button>
            <el-button
              size="mini"
              :disabled="currentPage >= totalPages"
              @click="handlePageChange(currentPage + 1)"
            >
              <LucideIcon name="chevron-right" :size="14" />
            </el-button>
          </div>
        </div>
        <!-- Tracker详情卡片；列表模式与传统模式共用完整弹框骨架 -->
        <TrackerDetailCard
          :visible="!!currentRow"
          layout="traditional"
          :torrent-name="(currentRow && currentRow.name) || ''"
          :active-tab.sync="activeDetailTab"
          :tabs="detailTabs"
          :tracker-info="(currentRow && (currentRow.tracker_info || currentRow.trackerInfo)) || []"
          :error-reason="getTorrentErrorReason(currentRow)"
          :files-state="detailFilesState"
          :peers-state="detailPeersState"
          :media-state="detailMediaState"
          @close="closeDetailPanel"
          @reannounce="handleTrackerReannounce"
          @refresh="handleDetailRefresh"
        />
      </div>
    </div>

    <!-- 底部全局状态栏 -->
    <div class="global-statusbar-compact">
      <div class="statusbar-section">
        <div class="connection-dot"></div>
        <span style="color: var(--color-text-secondary);">{{ $t('torrent.list.connected') }}</span>
      </div>
      <div class="statusbar-sep"></div>
      <div class="statusbar-section">
        <div class="global-speed">
          <span class="speed-icon down">↓</span>
          <span class="speed-val" style="color: #3b82f6;">{{ formatSpeed(globalDownloadSpeed) }}</span>
        </div>
        <div class="global-speed">
          <span class="speed-icon up">↑</span>
          <span class="speed-val" style="color: var(--color-success);">{{ formatSpeed(globalUploadSpeed) }}</span>
        </div>
      </div>
      <div class="statusbar-sep"></div>
      <div class="statusbar-section">
        <span class="label">{{ $t('torrent.list.activeLabel') }}</span>
        <span style="color: var(--color-text-primary);">{{ activeTorrentCount }}</span>
        <span class="label">/ {{ total }}</span>
      </div>
      <div class="statusbar-right">
        <div
          v-for="downloader in downloaderList"
          :key="downloader.downloader_id"
          class="statusbar-section"
        >
          <span class="label">{{ downloader.nickname }}</span>
          <span style="color: var(--color-success);">●</span>
        </div>
      </div>
    </div>

    <!-- 复用现有对话框组件 -->
    <TorrentAddDialog
      :visible.sync="showAddDialog"
      :downloaders="downloaderList"
      @confirm="handleAdd"
      @batch-complete="handleBatchAddCompleted"
    />

    <!-- P0新增：修改保存路径 -->
    <SetLocationDialog
      :visible.sync="showSetLocationDialog"
      :torrents="selectedTorrentsForLocation"
      @success="handleSetLocationSuccess"
    />

    <!-- P0新增：批量转移 -->
    <BatchTransferDialog
      :visible.sync="showBatchTransferDialog"
      :torrents="multipleSelection"
      @success="handleBatchTransferSuccess"
    />

    <!-- P0新增：Tracker操作（增/改/替换） -->
    <TrackerOperationDialog
      :visible.sync="showTrackerOperationDialog"
      :selected-torrents="selectedTorrentsForTracker"
      :operation-type="trackerOperationType"
      @success="handleTrackerOperationSuccess"
    />

    <!-- P0新增：全局替换Tracker -->
    <GlobalReplaceTrackerDialog
      :visible.sync="showGlobalReplaceDialog"
      @success="handleGlobalReplaceSuccess"
    />

    <!-- 快捷删除重复种子 -->
    <QuickDeleteDuplicatesDialog
      :visible.sync="showQuickDeleteDuplicatesDialog"
      @close="showQuickDeleteDuplicatesDialog = false"
      @deleted="handleQuickDeleteDeleted"
    />

    <!-- P1新增：高级搜索 -->
    <el-dialog
      :visible.sync="showAdvancedSearchDialog"
      width="80%"
      :close-on-click-modal="false"
      :close-on-press-escape="false"
      append-to-body
      class="advanced-search-dialog"
    >
      <template slot="title">
        <span class="dialog-title-with-icon">
          <LucideIcon name="sliders-horizontal" :size="16" />
          <span>{{ $t('torrent.list.advancedSearch') }}</span>
        </span>
      </template>
      <AdvancedSearchWorkspace
        ref="advancedSearchBuilder"
        :searching="advancedSearchSearching"
        :sort-by="listQuery.sort_by"
        :sort-order="listQuery.sort_order"
        @search="handleAdvancedSearchFromBuilder"
        @reset="handleResetAdvancedSearch"
        @template-loaded="handleAdvancedTemplateLoaded"
      />
    </el-dialog>

    <!-- P2-2 列设置 -->
    <el-dialog
      :visible.sync="showColumnSettings"
      width="500px"
      append-to-body
    >
      <template slot="title">
        <span class="dialog-title-with-icon">
          <LucideIcon name="settings" :size="16" />
          <span>{{ $t('torrent.list.toolbar.columns') }}</span>
        </span>
      </template>
      <div class="columns-grid-trad">
        <label
          v-for="column in columnSettingsDraft"
          :key="column.key"
          class="column-checkbox-trad"
        >
          <input type="checkbox" v-model="column.visible" />
          <span>{{ $t(column.labelKey) }}</span>
        </label>
      </div>
      <span slot="footer" class="dialog-footer">
        <el-button size="small" @click="resetColumnSettings">{{ $t('torrent.list.columnSettings.reset') }}</el-button>
        <el-button size="small" @click="handleResetColumnWidths">{{ $t('torrent.list.columnSettings.resetWidths') }}</el-button>
        <el-button size="small" @click="showColumnSettings = false">{{ $t('common.cancel') }}</el-button>
        <el-button size="small" type="primary" @click="applyColumnSettings">{{ $t('torrent.list.columnSettings.apply') }}</el-button>
      </span>
    </el-dialog>
  </div>
</template>

<script lang="ts">
import { Component } from 'vue-property-decorator'
import { apiResponseMessage } from '@/i18n'
import { mixins } from 'vue-class-component'
import { ViewModeModule, ViewModeType } from '@/store/modules/viewMode'
import TorrentAddDialog from './components/TorrentAddDialog.vue'
import SetLocationDialog from './components/SetLocationDialog.vue'
import BatchTransferDialog from './components/BatchTransferDialog.vue'
import TrackerOperationDialog from './components/TrackerOperationDialog.vue'
import GlobalReplaceTrackerDialog from './components/GlobalReplaceTrackerDialog.vue'
import TrackerDetailCard, {
  DEFAULT_TRACKER_DETAIL_TABS
} from './components/TrackerDetailCard.vue'
import type { TrackerDetailTab } from './components/TrackerDetailCard.vue'
import QuickDeleteDuplicatesDialog from '@/components/torrents/QuickDeleteDuplicatesDialog.vue'
import AdvancedSearchWorkspace from '@/components/torrents/AdvancedSearchWorkspace.vue'
import AdvancedMultiSelect from '@/components/torrents/AdvancedMultiSelect.vue'
import type { SelectOption } from '@/components/torrents/AdvancedMultiSelect.vue'
import FilterGroup from '@/components/torrents/FilterGroup.vue'
import PageSizeCombobox from '@/components/torrents/PageSizeCombobox.vue'
import TorrentBatchMixin from './mixins/torrentBatch'
import SpeedPollingMixin from './mixins/speedPolling'
import ColumnResizeMixin from './mixins/columnResize'
import TorrentErrorTooltipDismissMixin from './mixins/errorTooltipDismiss'
import TrackerDetailDataMixin from './mixins/detailTabsData'
// 复用现有 API、工具函数、状态配置
import {
  getTorrentList,
  pauseTorrents,
  resumeTorrents,
  recheckTorrents,
  reannounceTorrents,
  getDownloaderList,
  getActiveTorrents,
  reconcileRuntimeTorrentStates,
  advancedSearch,
  getDuplicateTorrents,
  applySearchTemplate,
  getTrackerDomains,
  type Torrent,
  type DownloaderSimple,
  type QueryTemplateConditions,
  type AdvancedSearchRequest
} from '@/api/torrents'
import { getAllCategories, getAllTags } from '@/api/tag-management'
import { localizedStatusOptions, getStatusIcon, getStatusText } from '@/constants/status-config'
import {
  formatFileSize,
  formatSpeed,
  formatDate,
  formatRatio,
  normalizeTorrent,
  normalizeTorrentStatus,
  normalizePaginatedResponse,
  extractErrorMessage,
  debounce
} from '@/utils/formatters'
// P0/P1下沉纯函数（防回归，避免复制列表模式逻辑）
import {
  assertSameDownloader,
  buildAdvancedSearchRequest,
  getTorrentSpeed as getTorrentSpeedFromSnapshot,
  deriveVisibleTorrentList,
  buildSpeedSnapshot,
  collectRuntimeStateReconcileCandidates,
  RuntimeListMembershipTracker,
  TerminalReloadTracker,
  isTorrentRowEffectivelyComplete,
  needsActiveSnapshotRefresh,
  buildAdvancedSearchRequestFromTemplateGroups,
  getTorrentErrorReason as sharedErrorReason,
  showTrackerErrorTag as sharedShowTrackerErrorTag,
  countMatchedTrackerRows
} from './utils/torrentBatch'
import type { SpeedUpdate } from './utils/torrentBatch'
import {
  buildTraditionalStatusFilterItems,
  getTraditionalStatusFilterValue,
  resolveTraditionalStatusFilterSelection
} from './utils/traditionalStatusFilter'
import type { StatusFilterItem } from './utils/traditionalStatusFilter'
import type { AdvancedSearchBuilderParams } from '@/components/torrents/advancedSearchState'
import { normalizeTraditionalPageSize } from './utils/traditionalPagination'
import { isCapabilityAvailable } from '@/api/platform-capabilities'
import {
  calculateTraditionalVirtualWindow,
  TRADITIONAL_VIRTUAL_OVERSCAN,
  TRADITIONAL_VIRTUAL_ROW_HEIGHT,
  TRADITIONAL_VIRTUAL_VIEWPORT_FALLBACK
} from './utils/traditionalVirtualList'
import type { TraditionalVirtualWindow } from './utils/traditionalVirtualList'
import {
  buildTorrentSpeedTargetIndex,
  getTraditionalTorrentRowKey,
  resolveTorrentSpeedTargets
} from './utils/traditionalTorrentIdentity'
import type {
  TorrentIdentityLike,
  TorrentSpeedTargetIndex
} from './utils/traditionalTorrentIdentity'

interface PageSizeSuggestion {
  value: string
}

interface TraditionalSpeedTarget extends TorrentIdentityLike {
  downloadSpeed?: number | null
  uploadSpeed?: number | null
  progress?: number | null
}

@Component({
  name: 'TraditionalView',
  components: {
    TorrentAddDialog,
    SetLocationDialog,
    BatchTransferDialog,
    TrackerOperationDialog,
    GlobalReplaceTrackerDialog,
    TrackerDetailCard,
    QuickDeleteDuplicatesDialog,
    FilterGroup,
    PageSizeCombobox,
    AdvancedSearchWorkspace,
    AdvancedMultiSelect
  }
})
export default class extends mixins(
  TorrentBatchMixin,
  SpeedPollingMixin,
  ColumnResizeMixin,
  TorrentErrorTooltipDismissMixin,
  TrackerDetailDataMixin
) {
  get level3Available(): boolean {
    return isCapabilityAvailable('level3_recycle')
  }

  get seedTransferAvailable(): boolean {
    return isCapabilityAvailable('seed_transfer')
  }
  // ====== 状态管理 ======
  private viewModeModule = ViewModeModule

  // ====== 列宽拖拽（ColumnResizeMixin 契约字段；默认值与 .col-* SCSS 兜底一致） ======
  protected columnWidthStorageKey = 'btdeck_traditional_column_widths'
  protected defaultColumnWidths: Record<string, number> = {
    checkbox: 36,
    statusIcon: 32,
    name: 200,
    size: 80,
    auxiliarySeedCount: 90,
    progress: 130,
    status: 145,
    download: 90,
    upload: 90,
    ratio: 60,
    downloader: 100,
    category: 130,
    savePath: 180,
    added: 120,
    actions: 100
  }

  /** 表级宽度：固定列（复选框/状态图标）+ 可见列宽之和（严格列宽，含名称列） */
  get tableMinWidth(): number {
    const optionalKeys = [
      'name', 'size', 'auxiliarySeedCount', 'progress', 'status', 'download', 'upload',
      'ratio', 'downloader', 'category', 'savePath', 'added'
    ]
    const visibleKeys = [
      ...optionalKeys.filter(key => this.getColumnSetting(key).visible),
      'actions'
    ]
    return this.sumColumnWidths(['checkbox', 'statusIcon', ...visibleKeys])
  }

  // ====== 数据状态 ======
  private list: any[] = []
  private total = 0
  private listLoading = true
  private multipleSelection: any[] = []

  // 实时速度轮询
  // 实时速度轮询（speedTimer/speedPollingActive 由 SpeedPollingMixin 提供）
  private speedSnapshotReady = false
  private activeSpeedMap: Record<string, {
    downloadSpeed: number
    uploadSpeed: number
    progress: number
    status?: string
    downloadComplete?: boolean
  }> = {}
  private torrentSpeedTargetIndex: TorrentSpeedTargetIndex<TraditionalSpeedTarget> = buildTorrentSpeedTargetIndex([])
  private activeListRetryPending = false
  private activeListRetryInFlight = false
  private runtimeStateMisses: Record<string, number> = {}
  private runtimeStateReconcileInFlight = false
  private runtimeListMembership = new RuntimeListMembershipTracker()
  /** 终态整表刷新去重：同一复合键完成证据只触发一次 getList（防滞后窗口每秒刷新循环）。
   * 筛选/模板/排查模式等上下文变化处 clear()；排序/翻页/手动刷新不清——去重键是
   * downloader+hash 行身份键与行序无关，翻页与手动刷新本身即 getList。 */
  private terminalReloadTracker = new TerminalReloadTracker()

  // 分类和标签数据
  private categoryList: string[] = []
  private tagList: string[] = []

  // 分页
  private currentPage = 1
  private pageSize = 20
  private pageSizeInput = '20'
  private pageSizeOptions = [20, 50, 100, 500, 1000]
  private pageSizeDropdownExpanded = false

  // 固定高度表格使用虚拟窗口，只渲染可视行和少量缓冲行
  private tableScrollTop = 0
  private pendingTableScrollTop = 0
  private tableViewportHeight = TRADITIONAL_VIRTUAL_VIEWPORT_FALLBACK
  private tableScrollFrame: number | null = null
  private tableResizeObserver: ResizeObserver | null = null
  private listRequestSequence = 0

  // 复选框
  private selectAll = false
  private isIndeterminate = false

  // 弹窗状态
  private showAddDialog = false
  // P0新增弹窗状态
  private showSetLocationDialog = false
  private showBatchTransferDialog = false
  private showTrackerOperationDialog = false
  private showGlobalReplaceDialog = false

  // P0新增：修改路径 / Tracker操作 的选中种子载体
  private selectedTorrentsForLocation: any[] = []
  private selectedTorrentsForTracker: any[] = []
  private trackerOperationType: 'add' | 'replace' | 'modify' | '' = ''

  // P1新增：高级搜索 / 查找重复
  private showAdvancedSearchDialog = false
  private advancedSearchSearching = false
  // 快捷删除重复种子
  private showQuickDeleteDuplicatesDialog = false

  // 详情面板（detailFilesState/detailPeersState/handleDetailRefresh 由 TrackerDetailDataMixin 提供）
  private currentRow: any = null
  private activeDetailTab = 'tracker'
  private detailTabs: TrackerDetailTab[] = DEFAULT_TRACKER_DETAIL_TABS

  // 重复任务查询使用独立分页，避免翻页后意外回到普通列表
  private showingDuplicates = false
  private showingSameContent = false
  private showingSingleErrors = false
  private activeAdvancedSearchRequest: AdvancedSearchRequest | null = null

  // 查询参数（复用现有结构）
  private listQuery: any = {
    skip: 0,
    limit: 20,
    name_like: '',
    downloader_id: [],
    status: [],
    tracker_domain: [],
    category_like: '',
    tags_like: '',
    showActiveOnly: false, // P0#1：仅显示活动种子（UI 开关，映射为后端 active_only 过滤，total 口径一致）
    sort_by: 'added_date', // P1前置：统一蛇形，后端用 getattr(TorrentInfo, sort_by) 匹配ORM字段名
    sort_order: 'desc'
  }

  // 下载器列表
  private downloaderList: DownloaderSimple[] = []
  private trackerDomainList: string[] = []

  // P2-2 列设置（3列固定：checkbox/statusIcon/actions 不在此数组；11列可隐藏）
  private showColumnSettings = false
  // 双语 P6-1：label 改 labelKey（模板按当前语言渲染，语言切换响应式）
  private columnSettings = [
    { key: 'name', labelKey: 'torrent.list.column.nameShort', visible: true },
    { key: 'size', labelKey: 'torrent.list.column.size', visible: true },
    { key: 'auxiliarySeedCount', labelKey: 'torrent.list.column.auxiliarySeedCount', visible: true },
    { key: 'progress', labelKey: 'torrent.list.column.progress', visible: true },
    { key: 'status', labelKey: 'torrent.list.column.status', visible: true },
    { key: 'download', labelKey: 'torrent.list.column.downloadSpeed', visible: true },
    { key: 'upload', labelKey: 'torrent.list.column.uploadSpeed', visible: true },
    { key: 'ratio', labelKey: 'torrent.list.column.ratio', visible: true },
    { key: 'downloader', labelKey: 'torrent.list.column.downloaderShort', visible: true },
    { key: 'category', labelKey: 'torrent.list.column.category', visible: true },
    { key: 'savePath', labelKey: 'torrent.list.column.savePath', visible: true },
    { key: 'added', labelKey: 'torrent.list.column.addedDate', visible: true }
  ]

  // 列设置弹窗草稿（P7 V02-F01 修复：取消路径零副作用；与列表视图同构）
  private columnSettingsDraft: Array<{ key: string, labelKey: string, visible: boolean }> = []

  // 防抖搜索
  private debouncedSearch: any = null

  // ====== 计算属性 ======
  get totalPages() {
    return Math.ceil(this.total / this.pageSize)
  }

  get visiblePages() {
    const pages: number[] = []
    const showPages = 5
    let start = Math.max(1, this.currentPage - Math.floor(showPages / 2))
    let end = Math.min(this.totalPages, start + showPages - 1)

    if (end - start < showPages - 1) {
      start = Math.max(1, end - showPages + 1)
    }

    for (let i = start; i <= end; i++) {
      pages.push(i)
    }

    return pages
  }

  get sortedList() {
    // 委托给 mixin 的 sortedActiveList（逻辑单点维护，防回归 Bug#7）
    // 模板通过 sortedList 引用，这里做透传。
    // 第4参数固定 false：活动种子过滤已下沉到后端 active_only，此处仅保留"活跃优先排序"，
    // 关闭客户端二次过滤，避免与后端过滤叠加。
    return deriveVisibleTorrentList(
      this.list,
      this.activeSpeedMap,
      this.speedSnapshotReady,
      false
    )
  }

  get globalDownloadSpeed() {
    return Object.values(this.activeSpeedMap).reduce((sum, s) => sum + s.downloadSpeed, 0)
  }

  get globalUploadSpeed() {
    return Object.values(this.activeSpeedMap).reduce((sum, s) => sum + s.uploadSpeed, 0)
  }

  get activeTorrentCount() {
    return Object.keys(this.activeSpeedMap).length
  }

  // ====== 过滤器数据 ======
  get activeStatusFilterValue(): string {
    return getTraditionalStatusFilterValue(
      this.listQuery.status,
      this.listQuery.showActiveOnly
    )
  }

  get virtualWindow(): TraditionalVirtualWindow {
    return calculateTraditionalVirtualWindow(
      this.sortedList.length,
      this.tableScrollTop,
      this.tableViewportHeight,
      TRADITIONAL_VIRTUAL_ROW_HEIGHT,
      TRADITIONAL_VIRTUAL_OVERSCAN
    )
  }

  get virtualizedList() {
    return this.sortedList.slice(
      this.virtualWindow.startIndex,
      this.virtualWindow.endIndex
    )
  }

  get virtualTopSpacerHeight(): number {
    return this.virtualWindow.topSpacerHeight
  }

  get virtualBottomSpacerHeight(): number {
    return this.virtualWindow.bottomSpacerHeight
  }

  get visibleTableColumnCount(): number {
    return 3 + this.columnSettings.filter(column => column.visible).length
  }

  get statusFilterItems(): StatusFilterItem[] {
    return buildTraditionalStatusFilterItems(
      // 双语 P6-1：状态展示名按当前语言（localizedStatusOptions 同源）
      localizedStatusOptions().map(opt => ({
        icon: getStatusIcon(opt.value),
        label: opt.label,
        value: opt.value
      })),
      // 双语 P6-5：固定项（全部/活动中）同样按当前语言，不再硬编码中文
      {
        allLabel: this.$t('torrent.list.filters.all').toString(),
        activeLabel: this.$t('torrent.list.filters.activeStatus').toString()
      }
    )
  }

  get downloaderFilterItems(): StatusFilterItem[] {
    return [
      { icon: 'server', label: this.$t('torrent.list.filters.all').toString(), value: '' },
      ...this.downloaderList.map(d => ({
        icon: 'circle',
        label: d.nickname,
        value: d.downloader_id
      }))
    ]
  }

  get trackerDomainOptions(): SelectOption[] {
    return this.trackerDomainList.map(domain => ({
      value: domain,
      label: domain
    }))
  }

  get categoryFilterItems(): StatusFilterItem[] {
    const items = [
      { icon: 'folder', label: this.$t('torrent.list.filters.all').toString(), value: '' },
      ...this.categoryList.map(name => ({
        icon: 'folder-open',
        label: name,
        value: name
      }))
    ]
    return items
  }

  get tagFilterItems(): StatusFilterItem[] {
    const items = [
      { icon: 'tag', label: this.$t('torrent.list.filters.all').toString(), value: '' },
      ...this.tagList.map(name => ({
        icon: 'tag',
        label: name,
        value: name
      }))
    ]
    return items
  }

  // ====== 生命周期 ======
  public async created() {
    this.debouncedSearch = debounce(this.handleFilter, 300)
    this.loadColumnPreferences() // P2-2：加载列显隐偏好
    await this.fetchDownloaderList()
    await this.fetchTrackerDomains()
    await this.fetchCategoryAndTags()
    await this.getList()
    this.startSpeedPolling()

    // P1#9：处理从查询模板管理页跳转来的应用请求（traditional 模式下 index.vue 未挂载，
    // 路由参数需在本视图处理）
    await this.handleApplyTemplateFromRoute()
  }

  public mounted() {
    this.$nextTick(() => {
      this.updateTableViewportHeight()
      const tableContainer = this.$refs.tableContainer as HTMLElement | undefined
      if (tableContainer && typeof ResizeObserver !== 'undefined') {
        this.tableResizeObserver = new ResizeObserver(() => {
          this.updateTableViewportHeight()
        })
        this.tableResizeObserver.observe(tableContainer)
      }
    })
  }

  public beforeDestroy() {
    this.stopSpeedPolling()
    if (this.tableScrollFrame !== null) {
      window.cancelAnimationFrame(this.tableScrollFrame)
      this.tableScrollFrame = null
    }
    if (this.tableResizeObserver) {
      this.tableResizeObserver.disconnect()
      this.tableResizeObserver = null
    }
    // P2-I：调 mixin 的 loading 清理，防 4 等级删除轮询期间销毁残留遮罩
    (this as any).closeDeleteLoading && (this as any).closeDeleteLoading()
  }

  // ====== 数据获取 ======
  private async getList(activeSnapshotRetry = false) {
    if (this.showingDuplicates) {
      await this.fetchDuplicateTorrents(false, activeSnapshotRetry)
      return
    }

    this.activeAdvancedSearchRequest = null
    const requestSequence = this.prepareForListReplacement()
    this.listLoading = true
    try {
      const params = { ...this.listQuery }
      params.skip = (this.currentPage - 1) * this.pageSize
      params.limit = this.pageSize

      // "仅显示活动种子"下沉为后端 active_only 过滤（解决前端过滤导致 total 失真）。
      // showActiveOnly 仅作 UI 开关状态，映射成 active_only 传给后端。
      const showActive = params.showActiveOnly === true
      delete params.showActiveOnly
      if (showActive) {
        params.active_only = true
      }
      if (this.showingSameContent) {
        params.same_content_only = true
      }
      if (this.showingSingleErrors) {
        params.single_error_only = true
      }

      // 处理数组参数
      if (Array.isArray(params.downloader_id) && params.downloader_id.length > 0) {
        params.downloader_id = params.downloader_id.join(',')
      } else {
        delete params.downloader_id
      }

      if (Array.isArray(params.status) && params.status.length > 0) {
        params.status = params.status.join(',')
      } else {
        delete params.status
      }

      if (Array.isArray(params.tracker_domain) && params.tracker_domain.length > 0) {
        params.tracker_domain = params.tracker_domain.join(',')
      } else {
        delete params.tracker_domain
      }

      // 清理空值
      Object.keys(params).forEach(key => {
        if (params[key] === '' || params[key] === null || params[key] === undefined) {
          delete params[key]
        }
      })

      const response = await getTorrentList(params)
      if (requestSequence !== this.listRequestSequence) return
      if (needsActiveSnapshotRefresh(response, showActive)) {
        // 后端尚无完整活动快照时保留当前列表。速度轮询拿到 code=200 的完整快照后，
        // loadActiveSpeed 会触发一次受控重试。
        this.activeListRetryPending = true
        if (!activeSnapshotRetry) {
          await this.loadActiveSpeed()
        }
        return
      }
      this.activeListRetryPending = false

      const { list, total } = normalizePaginatedResponse<any>(response)

      // 规范化并提供默认 checked
      const normalizedList = list.map(normalizeTorrent).map(item => ({
        ...item,
        checked: false
      }))

      // "仅显示活动种子"过滤已下沉到后端（active_only），此处直接使用后端返回的 list 与 total，
      // 二者口径天然一致。sortedList 仅做"活动优先"排序，不再做客户端过滤。
      this.replaceTorrentList(normalizedList, total)

      // 观察日志：与后端 [tracker-domain-filter] debug 日志对账，验证命中标记口径
      console.debug(
        '[tracker-filter] total=%d 本页=%d 命中标记行=%d',
        total,
        normalizedList.length,
        countMatchedTrackerRows(normalizedList)
      )
    } catch (error) {
      if (requestSequence !== this.listRequestSequence) return
      console.error('获取种子列表失败:', error)
      this.$message.error('获取种子列表失败')
    } finally {
      if (requestSequence === this.listRequestSequence) {
        this.listLoading = false
      }
    }
  }

  private async fetchDownloaderList() {
    try {
      const response = await getDownloaderList()
      this.downloaderList = response.data || []
    } catch (error) {
      console.error('获取下载器列表失败:', error)
    }
  }

  private async fetchTrackerDomains() {
    try {
      const response = await getTrackerDomains()
      if (response.code === '200' && Array.isArray(response.data)) {
        this.trackerDomainList = response.data
      }
    } catch (error) {
      console.error('获取 Tracker 主域名失败:', error)
    }
  }

  private async fetchCategoryAndTags() {
    try {
      // 并发获取分类和标签
      const [categoryResponse, tagResponse] = await Promise.all([
        getAllCategories(),
        getAllTags()
      ])

      if (categoryResponse.code === '200' && categoryResponse.data) {
        this.categoryList = categoryResponse.data
      }

      if (tagResponse.code === '200' && tagResponse.data) {
        this.tagList = tagResponse.data
      }
    } catch (error) {
      console.error('获取分类和标签失败:', error)
    }
  }

  // ====== 实时速度轮询 ======
  // startSpeedPolling / stopSpeedPolling 由 SpeedPollingMixin 提供（含后台标签页暂停/恢复）

  /** 将实时快照更新应用到当前列表，始终按 downloader_id + hash 精确命中。 */
  private applySpeedUpdates(updates: SpeedUpdate[]): boolean {
    let terminalObserved = false
    updates.forEach(update => {
      const targets = resolveTorrentSpeedTargets(this.torrentSpeedTargetIndex, update)
      targets.forEach(torrent => {
        // 转移判定的前态必须在本循环对该行任何赋值（speed/progress/status）之前捕获：
        // buildSpeedSnapshot 会把完成证据的 status 改写为 'completed'，分支内延迟求值
        // 会让行永远呈现已终态、转移永不触发，合法的滞后首刷会被彻底杀死。
        const wasComplete = isTorrentRowEffectivelyComplete(torrent)
        torrent.downloadSpeed = update.downloadSpeed
        torrent.uploadSpeed = update.uploadSpeed
        torrent.progress = update.downloadComplete ? 100 : update.progress
        if (update.status) {
          torrent.status = normalizeTorrentStatus(update.status, update.status)
        }
        if (update.downloadComplete) {
          torrent.downloadComplete = true
          // 稳态证据（行已是终态，如做种行每轮带回 downloadComplete）不再报告，
          // 根治筛选下每秒 getList 的稳态循环；滞后窗口的重复触发由
          // terminalReloadTracker 按复合键去重兜底。
          if (!wasComplete) terminalObserved = true
        }
      })
    })
    return terminalObserved
  }

  private async reconcileRuntimeStates(
    candidates: Array<{ downloader_id: string, hash: string }>
  ): Promise<boolean> {
    if (!candidates.length || this.runtimeStateReconcileInFlight) return false
    this.runtimeStateReconcileInFlight = true
    try {
      const response = await reconcileRuntimeTorrentStates(candidates)
      const data = response.code === '200' && response.data
        ? response.data
        : null
      if (!data || !Array.isArray(data.list)) return false

      const reconcileSnapshot = buildSpeedSnapshot({
        status: response.status,
        msg: response.msg,
        code: '200',
        data: data.list
      })
      const terminalObserved = this.applySpeedUpdates(reconcileSnapshot.updates)
      // activeAdvancedSearchRequest 门控：getList 第一行会置空该标志，高级搜索
      // 期间终态触发会静默退出高级模式并洗掉结果（既存同源危害一并修除）。
      if (
        terminalObserved &&
        !this.activeAdvancedSearchRequest &&
        (this.listQuery.showActiveOnly ||
          (Array.isArray(this.listQuery.status) && this.listQuery.status.length > 0)) &&
        this.terminalReloadTracker.observeNewTerminal(reconcileSnapshot.updates)
      ) {
        await this.getList()
      }
      return true
    } catch (error) {
      console.debug('[速度轮询] 终态核验失败:', error)
      return false
    } finally {
      this.runtimeStateReconcileInFlight = false
    }
  }

  /**
   * 加载活跃种子实时速度和进度（对齐列表模式 index.vue:2177-2214）
   * 修复 Bug#3：原用原生 fetch + localStorage.getItem('token')，
   * token 实际存在 Cookie（cookies.ts:10），导致恒为 null → 401 → 速度永远为 0。
   * 改用封装的 getActiveTorrents()，复用统一 axios 拦截器（token 注入、401 跳登录）。
   */
  protected async loadActiveSpeed(): Promise<boolean> {
    const requestId = Date.now()
    try {
      const res = await getActiveTorrents()
      const snapshot = buildSpeedSnapshot(res)
      if ((snapshot.ready || snapshot.partial) && snapshot.activeSpeedMap && snapshot.torrentSpeedMap) {
        const newlyUnlistedKeys = this.runtimeListMembership.observe(
          this.list,
          snapshot.updates,
          snapshot.ready
        )
        let terminalObserved = this.applySpeedUpdates(snapshot.updates)
        this.activeSpeedMap = snapshot.ready
          ? snapshot.torrentSpeedMap
          : { ...this.activeSpeedMap, ...snapshot.torrentSpeedMap }
        if (newlyUnlistedKeys.length > 0) {
          // eslint-disable-next-line @typescript-eslint/no-this-alias
          const component = this
          terminalObserved = (await component.runtimeListMembership.refresh(
            () => component.list,
            snapshot.updates,
            () => component.getList(),
            updates => component.applySpeedUpdates(updates)
          )) || terminalObserved
        }
        if (snapshot.ready) {
          this.speedSnapshotReady = true
          const reconcile = collectRuntimeStateReconcileCandidates(
            this.list,
            snapshot.updates,
            this.runtimeStateMisses
          )
          this.runtimeStateMisses = reconcile.misses
          if (reconcile.candidates.length) {
            await this.reconcileRuntimeStates(reconcile.candidates)
          }
        }
        console.debug(`[速度轮询] 请求 ${requestId} 完成，更新 ${snapshot.count} 个活跃种子`)

        if (
          this.activeListRetryPending &&
          this.listQuery.showActiveOnly &&
          !this.activeListRetryInFlight
        ) {
          this.activeListRetryInFlight = true
          try {
            await this.getList(true)
          } finally {
            this.activeListRetryInFlight = false
          }
        }
        if (
          terminalObserved &&
          !this.activeAdvancedSearchRequest &&
          (this.listQuery.showActiveOnly ||
            (Array.isArray(this.listQuery.status) && this.listQuery.status.length > 0)) &&
          this.terminalReloadTracker.observeNewTerminal(snapshot.updates)
        ) {
          await this.getList()
        }
        return snapshot.ready
      }
      return false
    } catch (e) {
      // 静默失败，不影响主流程
      console.debug(`[速度轮询] 请求 ${requestId} 失败:`, e)
      return false
    }
  }

  private getTorrentSpeed(torrent: any, type: 'download' | 'upload'): number | null {
    if (!torrent || !torrent.hash) {
      return null
    }
    return getTorrentSpeedFromSnapshot(torrent, type, this.activeSpeedMap, this.speedSnapshotReady)
  }

  // ====== 工具方法 ======
  private formatFileSize = formatFileSize
  private formatSpeed = formatSpeed
  private formatDate = formatDate
  private formatRatio = formatRatio
  private getStatusIcon = getStatusIcon
  private getStatusText = getStatusText

  private getRatioClass(ratio: number | string) {
    const r = typeof ratio === 'string' ? parseFloat(ratio) : ratio
    if (r < 0.5) return 'low'
    if (r < 1.0) return 'mid'
    if (r < 2.0) return 'good'
    return 'great'
  }

  // ====== 事件处理 ======
  private handleFilter() {
    this.currentPage = 1
    // 筛选上下文变化：重置终态刷新去重
    this.terminalReloadTracker.clear()
    this.resetTableViewport()
    this.getList()
  }

  private handleSort(field: string) {
    if (this.listQuery.sort_by === field) {
      this.listQuery.sort_order = this.listQuery.sort_order === 'asc' ? 'desc' : 'asc'
    } else {
      this.listQuery.sort_by = field
      this.listQuery.sort_order = 'desc'
    }
    this.resetTableViewport()
    this.getList()
  }

  private handlePageChange(page: number) {
    this.currentPage = page
    this.resetTableViewport()
    if (this.activeAdvancedSearchRequest) {
      this.fetchAdvancedSearchPage()
    } else if (this.showingDuplicates) {
      this.fetchDuplicateTorrents()
    } else {
      this.getList()
    }
  }

  private queryPageSizeSuggestions(
    _queryString: string,
    callback: (suggestions: PageSizeSuggestion[]) => void
  ) {
    const suggestions = this.pageSizeOptions
      .map(size => ({ value: String(size) }))
    callback(suggestions)
  }

  private handlePageSizeSelect(suggestion: PageSizeSuggestion) {
    this.pageSizeDropdownExpanded = false
    this.applyPageSizeSelection(suggestion.value)
  }

  private handlePageSizeFocus() {
    this.pageSizeDropdownExpanded = true
  }

  private handlePageSizeBlur() {
    this.pageSizeDropdownExpanded = false
    this.applyPageSizeSelection(this.pageSizeInput)
  }

  private togglePageSizeDropdown() {
    this.pageSizeDropdownExpanded = !this.pageSizeDropdownExpanded
    if (!this.pageSizeDropdownExpanded) return
    this.$nextTick(() => {
      const combobox = this.$refs.pageSizeCombobox as PageSizeCombobox | undefined
      combobox?.focusInput()
    })
  }

  private applyPageSizeSelection(value: string | number) {
    const normalizedPageSize = normalizeTraditionalPageSize(value, this.pageSize)
    this.pageSizeInput = String(normalizedPageSize)
    this.pageSizeDropdownExpanded = false
    if (normalizedPageSize === this.pageSize) return

    this.pageSize = normalizedPageSize
    this.handlePageSizeChange()
  }

  private handlePageSizeChange() {
    this.currentPage = 1
    this.resetTableViewport()
    if (this.activeAdvancedSearchRequest) {
      this.fetchAdvancedSearchPage()
    } else if (this.showingDuplicates) {
      this.fetchDuplicateTorrents()
    } else {
      this.getList()
    }
  }

  private handleTableScroll(event: Event) {
    const target = event.currentTarget as HTMLElement
    this.pendingTableScrollTop = target.scrollTop
    if (this.tableScrollFrame !== null) return

    this.tableScrollFrame = window.requestAnimationFrame(() => {
      this.tableScrollTop = this.pendingTableScrollTop
      this.tableScrollFrame = null
    })
  }

  private updateTableViewportHeight() {
    const tableContainer = this.$refs.tableContainer as HTMLElement | undefined
    if (tableContainer && tableContainer.clientHeight > 0) {
      this.tableViewportHeight = tableContainer.clientHeight
    }
  }

  private resetTableViewport() {
    this.tableScrollTop = 0
    this.pendingTableScrollTop = 0
    if (this.tableScrollFrame !== null) {
      window.cancelAnimationFrame(this.tableScrollFrame)
      this.tableScrollFrame = null
    }
    this.$nextTick(() => {
      const tableContainer = this.$refs.tableContainer as HTMLElement | undefined
      if (tableContainer) {
        tableContainer.scrollTop = 0
      }
      this.updateTableViewportHeight()
    })
  }

  private handleSelectAll(checked: boolean) {
    this.list.forEach(item => {
      item.checked = checked
    })
    this.handleSelectionChange()
  }

  private handleSelectionChange() {
    this.multipleSelection = this.list.filter(item => item.checked)
    this.isIndeterminate = this.multipleSelection.length > 0 && this.multipleSelection.length < this.list.length
    this.selectAll = this.multipleSelection.length === this.list.length
  }

  private getTorrentRowKey(torrent: TorrentIdentityLike | null | undefined): string {
    return getTraditionalTorrentRowKey(torrent)
  }

  private isCurrentRow(torrent: TorrentIdentityLike | null | undefined): boolean {
    return Boolean(
      this.currentRow &&
      this.getTorrentRowKey(this.currentRow) === this.getTorrentRowKey(torrent)
    )
  }

  private handleRowClick(torrent: any) {
    if (this.isCurrentRow(torrent)) {
      this.currentRow = null
      return
    }
    this.currentRow = torrent
    this.activeDetailTab = 'tracker'
  }

  private closeDetailPanel() {
    this.currentRow = null
  }

  private getTorrentErrorReason(torrent: Torrent | null | undefined): string {
    return sharedErrorReason(torrent)
  }

  private showTrackerErrorTag(torrent: Torrent | null | undefined): boolean {
    return sharedShowTrackerErrorTag(torrent)
  }

  private prepareForListReplacement(): number {
    // 切页、筛选或切换数据源后旧行已不属于当前列表，立即关闭以阻止误操作。
    this.closeDetailPanel()
    this.listRequestSequence += 1
    return this.listRequestSequence
  }

  private replaceTorrentList(nextList: TraditionalSpeedTarget[], total: number) {
    this.closeDetailPanel()
    this.list = nextList
    this.total = total
    this.torrentSpeedTargetIndex = buildTorrentSpeedTargetIndex(nextList)
    // 新数据全部 checked:false，需同步清空批量选择，避免旧页任务被误操作。
    this.resetBatchSelection()
  }

  private toggleFilterPanel() {
    this.viewModeModule.toggleFilterPanel()
  }

  private switchViewMode(mode: ViewModeType) {
    this.viewModeModule.setViewMode(mode)
  }

  // 过滤器选择
  private handleStatusFilter(value: string) {
    const selection = resolveTraditionalStatusFilterSelection(value)
    this.listQuery.showActiveOnly = selection.showActiveOnly
    this.listQuery.status = selection.status
    this.handleFilter()
  }

  private handleDownloaderFilter(value: string) {
    if (value === '') {
      this.listQuery.downloader_id = []
    } else {
      this.listQuery.downloader_id = [value]
    }
    this.handleFilter()
  }

  private handleCategoryFilter(value: string) {
    this.listQuery.category_like = value
    this.handleFilter()
  }

  private handleTagFilter(value: string) {
    this.listQuery.tags_like = value
    this.handleFilter()
  }

  // ====== 辅助方法 ======
  // groupTorrentsByDownloader / 批量开始/暂停/重检 / 四级删除
  // 已由 TorrentBatchMixin 提供（mixins/torrentBatch.ts + utils/torrentBatch.ts），
  // 此处不再重复实现，消除「改一处忘一处」的回归风险。

  // ====== 批量操作 ======
  // handleBatchStart / handleBatchPause / handleBatchRecheck 由 mixin 提供，
  // 模板 @click 直接绑定 mixin 的方法（Vue 2 class mixin 合并后可访问）。

  // ====== 单个种子操作 ======
  private async handleTogglePause(torrent: any) {
    if (!torrent) return

    const downloaderId = torrent.downloader_id || torrent.downloaderId
    if (!downloaderId) {
      this.$message.error(this.$t('torrent.msg.missingDownloaderShort'))
      return
    }

    try {
      if (torrent.status === 'paused') {
        await resumeTorrents({ downloader_id: downloaderId, hashes: [torrent.hash] })
        this.$message.success(this.$t('torrent.msg.startTaskSuccess'))
      } else {
        await pauseTorrents({ downloader_id: downloaderId, hashes: [torrent.hash] })
        this.$message.success(this.$t('torrent.msg.pauseTaskSuccess'))
      }
      this.getList()
    } catch (error) {
      console.error('切换暂停状态失败:', error)
      this.$message.error(this.$t('torrent.msg.opFailed'))
    }
  }

  private async handleRecheck(torrent: any) {
    if (!torrent) return

    const downloaderId = torrent.downloader_id || torrent.downloaderId
    if (!downloaderId) {
      this.$message.error(this.$t('torrent.msg.missingDownloaderShort'))
      return
    }

    try {
      await recheckTorrents({ downloader_id: downloaderId, hashes: [torrent.hash] })
      this.$message.success(this.$t('torrent.msg.recheckSubmitted'))
      this.getList()
    } catch (error) {
      console.error('重检种子失败:', error)
      this.$message.error(this.$t('torrent.msg.recheckFailed'))
    }
  }

  private async handleAdd() {
    // TorrentAddDialog 内部已通过 addTorrentsBatch 完成种子添加，
    // 并在有成功项时才 emit('confirm', this.form)。本回调只需关闭对话框 + 刷新列表，
    // 不应再调用 addTorrent —— this.form 不含 torrent_file（File 对象），
    // 重复调用会触发 422（"Expected UploadFile, received: <class 'str'>"）。
    // 与 index.vue:1718 handleAdd 行为对齐。
    this.showAddDialog = false
    this.getList()
  }

  /** 202 后台添加真正完成后再拉一次权威列表，覆盖首次刷新早于入库的竞态。 */
  private async handleBatchAddCompleted() {
    // eslint-disable-next-line @typescript-eslint/no-this-alias
    const component = this
    await component.getList()
    await component.loadActiveSpeed()
  }

  // ====== P0#2 手动刷新（对齐列表模式，含静态+速度双刷新） ======
  private handleManualRefresh() {
    if (this.activeAdvancedSearchRequest) {
      this.fetchAdvancedSearchPage()
    } else if (this.showingDuplicates) {
      this.fetchDuplicateTorrents()
    } else {
      this.getList()
    }
    this.loadActiveSpeed()
  }

  // ====== 快捷操作 ======

  /**
   * 快捷操作下拉菜单命令分发
   */
  private async handleQuickActionCommand(command: string) {
    // 排查模式切换等效换筛选：重置终态刷新去重
    this.terminalReloadTracker.clear()
    if (command === 'inspect-same-content') {
      this.showingDuplicates = false
      this.showingSingleErrors = false
      this.showingSameContent = true
      this.activeAdvancedSearchRequest = null
      this.currentPage = 1
      this.listQuery.skip = 0
      this.resetTableViewport()
      await this.getList()
      this.$message.success(this.$t('torrent.msg.inspectSameContentDone', { count: this.total }))
    } else if (command === 'inspect-single-errors') {
      this.showingDuplicates = false
      this.showingSameContent = false
      this.showingSingleErrors = true
      this.activeAdvancedSearchRequest = null
      this.currentPage = 1
      this.listQuery.skip = 0
      this.resetTableViewport()
      await this.getList()
      this.$message.success(this.$t('torrent.msg.inspectSingleErrorDone', { count: this.total }))
    } else if (command === 'delete-duplicates') {
      this.showQuickDeleteDuplicatesDialog = true
    }
  }

  private async exitSameContentInspection() {
    this.showingSameContent = false
    this.currentPage = 1
    this.listQuery.skip = 0
    this.terminalReloadTracker.clear()
    this.resetTableViewport()
    await this.getList()
  }

  private async exitSingleErrorInspection() {
    this.showingSingleErrors = false
    this.currentPage = 1
    this.listQuery.skip = 0
    this.terminalReloadTracker.clear()
    this.resetTableViewport()
    await this.getList()
  }

  /**
   * 快捷删除重复种子完成后刷新列表
   */
  private handleQuickDeleteDeleted() {
    this.handleManualRefresh()
  }

  /** 单条 Tracker 汇报（在详情面板 Tracker tab 内触发） */
  private async handleTrackerReannounce(tracker: any, _index: number) {
    if (!this.currentRow?.hash) {
      this.$message.error(this.$t('torrent.msg.reannounceIncomplete'))
      return
    }
    const downloaderId = this.currentRow.downloader_id || this.currentRow.downloaderId
    this.$set(tracker, 'reannouncing', true)
    try {
      const response = await reannounceTorrents({
        hashes: [this.currentRow.hash],
        downloader_id: downloaderId
      })
      if (response.code === '200') {
        this.$message.success(this.$t('torrent.msg.reannounceSuccess'))
        await this.getList()
      } else {
        this.$message.error(apiResponseMessage(response, this.$t('torrent.msg.reannounceFailed')))
      }
    } catch (error) {
      const errorMessage = extractErrorMessage(error)
      console.error('Tracker汇报失败:', error)
      this.$message.error(errorMessage || this.$t('torrent.msg.reannounceFailed'))
    } finally {
      this.$set(tracker, 'reannouncing', false)
    }
  }

  // ====== P0#5 批量 Tracker 汇报（按下载器分组，复用 mixin groupBy） ======
  private async handleBatchReannounce() {
    if (this.multipleSelection.length === 0) {
      this.$message.warning(this.$t('torrent.msg.selectFirstReannounce'))
      return
    }
    try {
      const groups = this.groupTorrentsByDownloader(this.multipleSelection)
      const promises = Object.entries(groups).map(([downloaderId, torrents]) => {
        const hashes = torrents.map(t => t.hash)
        return reannounceTorrents({ downloader_id: downloaderId, hashes })
      })
      const responses = await Promise.allSettled(promises)
      const succeeded = responses.filter(r => r.status === 'fulfilled').length
      const failed = responses.filter(r => r.status === 'rejected').length
      const total = this.multipleSelection.length
      const downloaderCount = Object.keys(groups).length

      if (failed > 0) {
        this.$message.warning(this.$t('torrent.msg.reannouncePartial', { succeeded, failed, total }))
      } else {
        this.$message.success(this.$t('torrent.msg.reannounceBatchSuccess', { total, downloaderCount }))
      }
      this.getList()
    } catch (error) {
      console.error('Tracker汇报失败:', error)
      this.$message.error(this.$t('torrent.msg.reannounceBatchFailed'))
    }
  }

  // ====== P0#6 修改保存路径（单条+批量） ======
  private handleSetLocation(torrent: any) {
    this.selectedTorrentsForLocation = [torrent]
    this.showSetLocationDialog = true
  }

  private handleBatchSetLocation() {
    if (this.multipleSelection.length === 0) {
      this.$message.warning(this.$t('torrent.msg.selectFirst'))
      return
    }
    // 同源校验委托纯函数（防回归 P0-E）
    const check = assertSameDownloader(this.multipleSelection)
    if (!check.ok) {
      this.$message.warning(check.reason)
      return
    }
    this.selectedTorrentsForLocation = this.multipleSelection
    this.showSetLocationDialog = true
  }

  private handleSetLocationSuccess() {
    this.showSetLocationDialog = false
    this.getList()
  }

  // ====== P0#7 批量转移 ======
  private handleBatchTransfer() {
    if (this.multipleSelection.length === 0) {
      this.$message.warning(this.$t('torrent.msg.selectFirstTransfer'))
      return
    }
    const check = assertSameDownloader(this.multipleSelection)
    if (!check.ok) {
      this.$message.warning(check.reason)
      return
    }
    this.showBatchTransferDialog = true
  }

  private handleBatchTransferSuccess() {
    this.showBatchTransferDialog = false
    this.getList()
    this.$message.success(this.$t('torrent.msg.transferDone'))
  }

  // ====== P0#8 Tracker 操作（增/改/替换） ======
  private handleBatchTracker() {
    if (this.multipleSelection.length === 0) {
      this.$message.warning(this.$t('torrent.msg.selectFirstAction'))
      return
    }
    this.selectedTorrentsForTracker = [...this.multipleSelection]
    this.trackerOperationType = ''
    this.showTrackerOperationDialog = true
  }

  private handleTrackerOperationSuccess() {
    this.getList()
    this.$message.success(this.$t('torrent.msg.trackerOpSuccess'))
  }

  // ====== P0#9 全局替换 Tracker ======
  private handleGlobalReplaceSuccess() {
    this.getList()
    this.$message.success(this.$t('torrent.msg.globalReplaceSuccess'))
  }

  // ====== P1#8 高级搜索 ======
  private openAdvancedSearch() {
    this.showAdvancedSearchDialog = true
    // 对话框首次打开时组件才挂载；nextTick 后再调用，确保 $refs 就绪。
    // 每次打开都刷新分类/标签/下载器选项，保证下拉反映最新数据。
    this.$nextTick(() => {
      const builder = this.$refs.advancedSearchBuilder as { refreshFieldOptions?: () => void } | undefined
      builder?.refreshFieldOptions?.()
    })
  }

  private handleAdvancedSearchFromBuilder(searchParams: AdvancedSearchBuilderParams) {
    this.performAdvancedSearch(searchParams)
    this.showAdvancedSearchDialog = false
  }

  private handleResetAdvancedSearch() {
    // AdvancedSearchBuilder 在发出 reset 前已经完成内部重置；这里只处理反馈，
    // 避免再次调用 resetConditions 形成 reset 事件递归。
    this.$message.success(this.$t('torrent.msg.conditionsReset'))
  }

  private handleAdvancedTemplateLoaded(conditions: QueryTemplateConditions) {
    if (conditions.sort_by) {
      this.listQuery.sort_by = conditions.sort_by
    }
    if (conditions.sort_order) {
      this.listQuery.sort_order = conditions.sort_order
    }
  }

  /**
   * P1#8 执行高级搜索（解析逻辑委托 buildAdvancedSearchRequest 纯函数，防回归 P1-F）
   * 视图只保留「调 API + 设 list/total + 提示」
   */
  private async performAdvancedSearch(searchParams: AdvancedSearchBuilderParams) {
    this.advancedSearchSearching = true
    try {
      const { request, error } = buildAdvancedSearchRequest(
        searchParams,
        this.listQuery.sort_by || 'added_date',
        this.pageSize
      )
      if (error || !request) {
        this.$message.error(error || this.$t('torrent.msg.invalidSearchParams'))
        return
      }

      this.showingDuplicates = false
      this.showingSameContent = false
      this.showingSingleErrors = false
      this.currentPage = 1
      this.listQuery.skip = 0
      this.activeAdvancedSearchRequest = request as AdvancedSearchRequest
      this.resetTableViewport()
      await this.fetchAdvancedSearchPage('search')
    } catch (error) {
      const errorMessage = extractErrorMessage(error)
      console.error('高级搜索失败:', error)
      this.$message.error(errorMessage || this.$t('torrent.msg.advancedFailed'))
    } finally {
      this.advancedSearchSearching = false
    }
  }

  /** 当前高级搜索的统一分页入口，分页大小始终取组合框的实时值。 */
  private async fetchAdvancedSearchPage(successContext?: 'search' | 'template'): Promise<boolean> {
    const baseRequest = this.activeAdvancedSearchRequest
    if (!baseRequest) return false

    const requestSequence = this.prepareForListReplacement()
    const request: AdvancedSearchRequest = {
      ...baseRequest,
      page: this.currentPage,
      limit: this.pageSize
    }
    this.listLoading = true
    try {
      const response = await advancedSearch(request)
      if (
        requestSequence !== this.listRequestSequence ||
        baseRequest !== this.activeAdvancedSearchRequest
      ) return false

      if (response.code === '200' && response.data) {
        const nextList = (response.data.list || [])
          .map(normalizeTorrent)
          .map(item => ({ ...item, checked: false }))
        this.replaceTorrentList(nextList, response.data.total || 0)
        if (successContext === 'search') {
          this.$message.success(this.$t('torrent.msg.advancedDone', { count: this.total }))
        } else if (successContext === 'template') {
          this.$message.success(this.$t('torrent.msg.advancedTemplateApplied'))
        }
        return true
      }
      this.$message.error(apiResponseMessage(response, this.$t('torrent.msg.searchFailed')))
      return false
    } catch (error) {
      if (requestSequence !== this.listRequestSequence) return false
      const errorMessage = extractErrorMessage(error)
      console.error('高级搜索失败:', error)
      this.$message.error(errorMessage || this.$t('torrent.msg.searchFailed'))
      return false
    } finally {
      if (requestSequence === this.listRequestSequence) {
        this.listLoading = false
      }
    }
  }

  /**
   * P1#9 应用查询模板（按 conditions.source 分支）
   * - source=simple：回填 listQuery 并 getList()
   * - source=advanced：回填 AdvancedSearchBuilder 的 conditionGroups 并执行（依赖#8）
   */
  private async applyQueryTemplate(conditions: QueryTemplateConditions): Promise<boolean> {
    if (!conditions || !conditions.source) {
      this.$message.error(this.$t('torrent.msg.templateInvalid'))
      return false
    }
    try {
      if (conditions.source === 'simple' && conditions.listQuery) {
        this.showingDuplicates = false
        this.showingSameContent = false
        this.showingSingleErrors = false
        const saved = conditions.listQuery
        this.listQuery = {
          skip: 0,
          limit: this.listQuery.limit,
          name_like: saved.name_like ?? '',
          downloader_id: saved.downloader_id ? [...saved.downloader_id] : [],
          status: saved.status ? [...saved.status] : [],
          tracker_domain: saved.tracker_domain ? [...saved.tracker_domain] : [],
          category_like: saved.category_like ?? '',
          tags_like: saved.tags_like ?? '',
          showActiveOnly: saved.showActiveOnly ?? false,
          sort_by: saved.sort_by ?? 'added_date',
          sort_order: saved.sort_order ?? 'desc'
        }
        this.currentPage = 1
        // 模板重建筛选上下文：重置终态刷新去重
        this.terminalReloadTracker.clear()
        this.resetTableViewport()
        await this.getList()
        this.$message.success(this.$t('torrent.msg.templateApplied'))
        return true
      } else if (conditions.source === 'advanced' && conditions.condition_groups) {
        const sortBy = conditions.sort_by || this.listQuery.sort_by || 'added_date'
        const sortOrder = conditions.sort_order || this.listQuery.sort_order || 'desc'
        this.listQuery.sort_by = sortBy
        this.listQuery.sort_order = sortOrder
        const builderRef = this.$refs.advancedSearchBuilder as any
        if (builderRef && typeof builderRef.applyTemplateGroups === 'function') {
          builderRef.applyTemplateGroups(conditions.condition_groups, {
            sort_by: sortBy,
            sort_order: sortOrder
          })
        }
        const { request, error } = buildAdvancedSearchRequestFromTemplateGroups(
          conditions.condition_groups,
          sortBy,
          sortOrder,
          this.pageSize
        )
        if (error || !request) {
          this.$message.error(error || this.$t('torrent.msg.invalidSearchParams'))
          return false
        }
        this.showingDuplicates = false
        this.showingSameContent = false
        this.showingSingleErrors = false
        this.currentPage = 1
        this.listQuery.skip = 0
        this.activeAdvancedSearchRequest = request as AdvancedSearchRequest
        this.resetTableViewport()
        return await this.fetchAdvancedSearchPage('template')
      } else {
        this.$message.warning(this.$t('torrent.msg.unsupportedTemplate'))
      }
    } catch (error) {
      this.$message.error(this.$t('torrent.msg.applyTemplateFailedWith', { message: (error as Error).message }))
    }
    return false
  }

  /** P1#9 处理路由 query 中的 apply_template_id（从查询模板管理页跳转来） */
  private async handleApplyTemplateFromRoute() {
    const templateId = this.$route.query.apply_template_id as string | undefined
    if (!templateId) return
    let applied = false
    try {
      const response = await applySearchTemplate(templateId)
      if (response.code === '200' && response.data) {
        const conditions = response.data.conditions
        if (conditions) {
          applied = await this.applyQueryTemplate(conditions)
        }
      } else {
        this.$message.error(apiResponseMessage(response, this.$t('torrent.msg.applyTemplateFailed')))
      }
    } catch (error) {
      this.$message.error(this.$t('torrent.msg.applyTemplateFailedWith', { message: (error as Error).message }))
    }
    if (applied) {
      // 清除 query 参数，避免刷新重复应用
      this.$router.replace({ query: {} })
    }
  }

  // ====== P1#10 查找重复任务 ======
  private async handleDuplicateSearchToggle(enabled: boolean) {
    this.showingDuplicates = enabled
    if (enabled) {
      this.showingSameContent = false
      this.showingSingleErrors = false
    }
    this.activeAdvancedSearchRequest = null
    this.currentPage = 1
    this.listQuery.skip = 0
    // 数据源模式切换等效换筛选：重置终态刷新去重
    this.terminalReloadTracker.clear()
    this.resetTableViewport()
    if (!enabled) {
      await this.getList()
      return
    }

    await this.fetchDuplicateTorrents(true)
  }

  private async fetchDuplicateTorrents(showResultMessage = false, activeSnapshotRetry = false) {
    this.activeAdvancedSearchRequest = null
    const requestSequence = this.prepareForListReplacement()
    this.listLoading = true
    try {
      const downloaderId = this.listQuery.downloader_id.length > 0
        ? this.listQuery.downloader_id.join(',')
        : undefined
      const status = this.listQuery.status.length > 0
        ? this.listQuery.status.join(',')
        : undefined
      const response = await getDuplicateTorrents({
        name_like: this.listQuery.name_like || undefined,
        downloader_id: downloaderId,
        status,
        category_like: this.listQuery.category_like || undefined,
        tags_like: this.listQuery.tags_like || undefined,
        page: this.currentPage,
        pageSize: this.pageSize,
        sort_by: this.listQuery.sort_by,
        sort_order: this.listQuery.sort_order,
        active_only: this.listQuery.showActiveOnly || undefined
      })
      if (requestSequence !== this.listRequestSequence) return
      if (needsActiveSnapshotRefresh(response, this.listQuery.showActiveOnly)) {
        this.activeListRetryPending = true
        if (!activeSnapshotRetry) {
          await this.loadActiveSpeed()
        }
        return
      }
      this.activeListRetryPending = false
      const { list, total } = normalizePaginatedResponse<any>(response)
      const nextList = list.map(normalizeTorrent).map(item => ({ ...item, checked: false }))
      this.replaceTorrentList(nextList, total)
      if (showResultMessage) {
        this.$message.success(this.$t('torrent.msg.duplicatesFound', { count: total }))
      }
    } catch (error) {
      if (requestSequence !== this.listRequestSequence) return
      const errorMessage = extractErrorMessage(error)
      console.error('查找重复失败:', error)
      this.$message.error(errorMessage || '查找重复失败')
    } finally {
      if (requestSequence === this.listRequestSequence) {
        this.listLoading = false
      }
    }
  }

  // ====== P2-2 列设置 ======
  private getColumnSetting(key: string) {
    return this.columnSettings.find(col => col.key === key) || { visible: true }
  }

  /** 打开列设置弹窗：先快照当前勾选态到草稿（Cancel 零副作用的前提） */
  private openColumnSettings() {
    this.columnSettingsDraft = this.columnSettings.map(col => ({
      key: col.key,
      labelKey: col.labelKey,
      visible: col.visible
    }))
    this.showColumnSettings = true
  }

  private resetColumnSettings() {
    // 仅作用于草稿：重置也是待确认变更，Cancel 可一并放弃（P7 V02-F01）
    this.columnSettingsDraft.forEach(column => { column.visible = true })
  }

  /** 列设置菜单：全部列宽恢复默认（ColumnResizeMixin 提供 resetColumnWidths） */
  private handleResetColumnWidths() {
    this.resetColumnWidths()
    this.$message.success(this.$t('torrent.list.columnSettings.widthsReset'))
  }

  private applyColumnSettings() {
    // 提交草稿回 columnSettings（此前 v-model 直绑实数组，取消即生效——P7 V02-F01）
    this.columnSettingsDraft.forEach(draft => {
      const column = this.columnSettings.find(col => col.key === draft.key)
      if (column) column.visible = draft.visible
    })
    this.showColumnSettings = false
    this.saveColumnPreferences()
    this.$message.success(this.$t('torrent.list.columnSettings.saved'))
  }

  private saveColumnPreferences() {
    const visibility = this.columnSettings.reduce((acc, col) => {
      acc[col.key] = col.visible
      return acc
    }, {} as Record<string, boolean>)
    // P2-J：用独立 key，与列表模式 torrents_columns_visibility 分开（两视图列结构不同）
    localStorage.setItem('traditional_columns_visibility', JSON.stringify(visibility))
  }

  private loadColumnPreferences() {
    const saved = localStorage.getItem('traditional_columns_visibility')
    if (!saved) return
    try {
      const visibilityMap = JSON.parse(saved)
      this.columnSettings.forEach(col => {
        if (col.key in visibilityMap) {
          col.visible = visibilityMap[col.key]
        }
      })
    } catch (e) {
      console.error('加载列设置失败:', e)
    }
  }
}
</script>

<style lang="scss" scoped>
// 复用现有样式变量
@import '@/styles/traditional-view-theme.scss';

.torrent-error-alert {
  margin-bottom: 10px;
}

.same-content-list-alert {
  margin: 0 10px 10px;
}

.single-error-list-alert {
  margin: 0 10px 10px;
}

// 对话框标题：图标 + 文本对齐（el-dialog #title slot）
.dialog-title-with-icon {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  color: var(--color-text-primary);
  font-size: 15px;
  font-weight: 600;
  line-height: 1.2;
}

.traditional-page {
  // 与列表模式一致锁定到当前视口，避免表格高度随种子数量变化
  height: calc(100vh - 84px);
  display: flex;
  flex-direction: column;
  background: var(--color-bg-primary);
  border-radius: var(--radius-md);
  box-shadow: var(--shadow-sm);
  overflow: hidden;
}

.page-body {
  flex: 1;
  display: flex;
  min-height: 0;
  overflow: hidden;
}

.filter-panel,
.filter-panel-content {
  min-height: 0;
}

.filter-panel-content {
  overscroll-behavior: contain;
  scrollbar-gutter: stable;
}

.tracker-domain-filter {
  padding: 5px 6px 8px;
  margin-bottom: 2px;
}

.filter-group-title {
  padding: 0 6px 5px;
  color: var(--color-text-tertiary);
  font-size: 11px;
  font-weight: var(--font-weight-semibold);
  letter-spacing: 0.3px;
  text-transform: uppercase;
}

.toolbar-left,
.toolbar-center,
.toolbar-right {
  display: flex;
  align-items: center;
}

.toolbar-center {
  flex: 1;
  justify-content: center;
  gap: 8px;
}

.filter-toggle-btn {
  font-size: 16px;
}

.tool-divider {
  width: 1px;
  height: 18px;
  background: var(--color-border-primary);
  margin: 0 3px;
}

.search-input {
  width: 220px;

  ::v-deep .el-input__inner {
    font-size: 12px;
  }
}

.manual-refresh-btn {
  padding: 0 6px;
}

.duplicate-search-switch {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-height: 28px;
  padding: 0 8px;
  color: var(--color-text-secondary);
  font-size: 12px;
  font-weight: var(--font-weight-medium, 500);
  background: var(--color-bg-primary);
  border: 1px solid var(--color-border-primary);
  border-radius: var(--radius-sm);
  cursor: pointer;
  transition: all var(--transition-fast, 150ms);

  &:hover {
    border-color: var(--color-success);
  }

  &.is-active {
    color: var(--color-success-dark);
    background: var(--color-success-light);
    border-color: var(--color-success);
  }
}

// P0新增：批量操作行（容纳进阶批量操作，避免主 toolbar 过挤）
.traditional-batch-ops {
  display: flex;
  align-items: center;
  gap: 2px;
  padding: 4px 10px;
  background: var(--color-bg-secondary);
  border-bottom: 1px solid var(--color-border-primary);
  flex-shrink: 0;

  .el-button--text {
    font-size: 12px;
    padding: 3px 6px;
  }
}

.selection-info {
  font-size: 11px;
  color: var(--color-text-tertiary);
  padding: 3px 7px;
  background: var(--color-bg-tertiary);
  border-radius: var(--radius-sm);
  display: none;

  &.visible {
    display: flex;
    align-items: center;
    gap: 4px;
  }

  .count {
    color: var(--color-primary);
    font-weight: var(--font-weight-semibold);
  }
}

.view-switcher {
  display: flex;
  background: var(--color-bg-tertiary);
  border-radius: var(--radius-sm);
  padding: 2px;
  gap: 1px;

  .el-button--text {
    &.active {
      background: var(--color-primary);
      color: white;
    }
  }
}

.table-area {
  --trad-pagination-height: 38px;
  --trad-row-height: 32px;
  flex: 1;
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
  position: relative;
  overflow: hidden;
}

.table-container {
  // height: 0 配合 flex 固定为剩余可视高度，内容只在容器内部滚动
  flex: 1 1 0;
  height: 0;
  min-height: 0;
  overflow: auto;
  position: relative;
  overscroll-behavior: contain;
  scrollbar-gutter: stable;

  // 使用项目滚动条样式
  &::-webkit-scrollbar {
    width: var(--scrollbar-width);
    height: var(--scrollbar-height);
  }

  &::-webkit-scrollbar-thumb {
    background: var(--scrollbar-thumb-bg);
    border-radius: var(--scrollbar-border-radius);
  }

  &::-webkit-scrollbar-thumb:hover {
    background: var(--scrollbar-thumb-bg-hover);
  }
}

.traditional-table {
  // 兜底值：运行时由 tableMinWidth computed 内联绑定 width/minWidth（可见列宽
  // 之和，严格列宽含名称列），列宽拖宽后横向滚动条自适应；此静态值仅在首帧/无脚本回退时生效。
  min-width: 1435px;

  tbody .torrent-row {
    height: var(--trad-row-height);

    > td {
      height: var(--trad-row-height);
      box-sizing: border-box;
    }
  }

  tbody .virtual-spacer-row {
    border: 0;
    cursor: default;
    pointer-events: none;
    transition: none;

    &:hover {
      background: transparent;
    }

    > td {
      padding: 0;
      border: 0;
      line-height: 0;
    }
  }
}

// 名称单元格文字随列宽省略（td 的 overflow 兜底只裁剪不产生"..."，需在内容块上生效）
.torrent-name-cell {
  overflow: hidden;
  text-overflow: ellipsis;
}

// 表格列宽（兜底；运行时由 columnWidthStyle 内联宽覆盖，qBittorrent 风格严格列宽）
.col-checkbox { width: 36px; text-align: center !important; }
.col-status-icon { width: 32px; text-align: center !important; }
.col-name { width: 200px; }
.col-size { width: 80px; }
.col-progress { width: 130px; }
.col-status { width: 145px; }
.col-downspeed { width: 90px; }
.col-upspeed { width: 90px; }
.col-ratio { width: 60px; }
.col-downloader { width: 100px; }
.col-category { width: 130px; }
.col-save-path { width: 180px; }
.col-added { width: 120px; }
.col-actions { width: 100px; }

.table-pagination {
  display: flex;
  align-items: center;
  justify-content: space-between;
  height: var(--trad-pagination-height);
  min-height: var(--trad-pagination-height);
  box-sizing: border-box;
  padding: 4px 10px;
  background: var(--color-bg-primary);
  border-top: 1px solid var(--color-border-primary);
  font-size: 11px;
  color: var(--color-text-tertiary);
  flex-shrink: 0;
  position: relative;
  z-index: 30;

  .pagination-info {
    display: flex;
    align-items: center;
    gap: 6px;
  }

  .pagination-controls {
    display: flex;
    align-items: center;
    gap: 1px;

    .el-button--mini {
      &.active {
        background: var(--color-primary);
        color: white;
        border-color: var(--color-primary);
      }
    }
  }

}

// P2-2 列设置对话框
.columns-grid-trad {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 10px 16px;

  .column-checkbox-trad {
    display: flex;
    align-items: center;
    gap: 6px;
    font-size: 13px;
    color: var(--color-text-primary);
    cursor: pointer;

    input[type='checkbox'] {
      cursor: pointer;
    }
  }
}
</style>

<style lang="scss">
/* 高级搜索弹窗限高（非 scoped：本弹窗 append-to-body 脱离组件树，scoped
   data-v 无法命中，参照 TransferDialog 非 scoped 块模式；类名组件专属，
   不影响其它弹窗）。workspace builder 已有 overflow:auto，此处给 body
   高度约束形成内部滚动，防止条件组增多后内容无限撑高。 */
.advanced-search-dialog .el-dialog__body {
  max-height: calc(88vh - 120px);
  overflow-y: auto;
}
</style>
