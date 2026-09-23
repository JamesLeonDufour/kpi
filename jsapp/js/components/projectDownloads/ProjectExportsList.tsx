import { Flex, Text } from '@mantine/core'
import { useClipboard } from '@mantine/hooks'
import React, { useEffect, useRef, useState } from 'react'
import {
  assetsExportsRetrieve,
  useAssetsExportSettingsList,
  useAssetsExportsDestroy,
  useAssetsExportsList,
} from '#/api/react-query/survey-data'
import { getLanguageIndex } from '#/assetUtils'
import bem from '#/bem'
import ActionIcon from '#/components/common/ActionIcon'
import Menu from '#/components/common/Menu'
import SimpleTable from '#/components/common/SimpleTable'
import Button from '#/components/common/button'
import Icon from '#/components/common/icon'
import LoadingSpinner from '#/components/common/loadingSpinner'
import { PERMISSIONS_CODENAMES } from '#/components/permissions/permConstants'
import { userCan } from '#/components/permissions/utils'
import ExportFetcher from '#/components/projectDownloads/exportFetcher'
import { findMatchingExportSettingForExport } from '#/components/projectDownloads/exportSettingsMatchUtils'
import {
  EXPORT_FORMATS,
  EXPORT_TYPES,
  ExportStatusName,
  type ExportTypeDefinition,
} from '#/components/projectDownloads/exportsConstants'
import { openDeleteExportModal } from '#/components/projectDownloads/openDeleteExportModal'
import type { AssetResponse, ExportDataLang, ExportDataResponse, ExportSetting } from '#/dataInterface'
import envStore from '#/envStore'
import { formatTime, notify } from '#/utils'

/** Appended to the instance's `support_url`. */
const SYNCHRONOUS_EXPORTS_SUPPORT_URL = 'synchronous_exports.html'

interface ProjectExportsListProps {
  asset: AssetResponse
  selectedExportType: ExportTypeDefinition
}

/**
 * Component that displays all available downloads (for logged in user only).
 */
export default function ProjectExportsList(props: ProjectExportsListProps) {
  const [isComponentReady, setIsComponentReady] = useState(false)
  const [rows, setRows] = useState<ExportDataResponse[]>([])
  const [deletingExports, setDeletingExports] = useState<Set<string>>(new Set())
  const exportFetchersRef = useRef<Map<string, ExportFetcher>>(new Map())
  const exportsListQuery = useAssetsExportsList(props.asset.uid)
  const deleteExportMutation = useAssetsExportsDestroy()
  const clipboard = useClipboard({ timeout: 2000 })

  // Synchronous export URLs (`data_url_csv` / `data_url_xlsx`) belong to saved
  // export *settings*, not to the finished export tasks listed here. Exporting
  // from the UI saves a setting first, so an export can usually be traced back
  // to the setting that produced it — see `exportSettingsMatchUtils`.
  const exportSettingsQuery = useAssetsExportSettingsList(props.asset.uid)
  const exportSettings: ExportSetting[] =
    exportSettingsQuery.isSuccess && exportSettingsQuery.data.status === 200
      ? (exportSettingsQuery.data.data.results as unknown as ExportSetting[])
      : []

  function copySyncLink(url: string, formatLabel: string) {
    clipboard.copy(url)
    notify(t('##format## sync link copied to clipboard').replace('##format##', formatLabel))
  }

  function stopExportFetcher(exportUid: string) {
    const exportFetcher = exportFetchersRef.current.get(exportUid)
    if (exportFetcher) {
      exportFetcher.stop()
    }
    exportFetchersRef.current.delete(exportUid)
  }

  function stopAllExportFetchers() {
    for (const exportUid of exportFetchersRef.current.keys()) {
      stopExportFetcher(exportUid)
    }
  }

  function addExportFetcher(exportUid: string) {
    exportFetchersRef.current.set(exportUid, new ExportFetcher(() => fetchExport(exportUid)))
  }

  function checkExportFetcher(exportUid: string, exportStatus: ExportStatusName) {
    if (
      exportStatus !== ExportStatusName.error &&
      exportStatus !== ExportStatusName.complete &&
      !exportFetchersRef.current.has(exportUid)
    ) {
      addExportFetcher(exportUid)
    }

    if (exportStatus === ExportStatusName.error || exportStatus === ExportStatusName.complete) {
      stopExportFetcher(exportUid)
    }
  }

  async function fetchExport(exportUid: string) {
    try {
      const response = await assetsExportsRetrieve(props.asset.uid, exportUid)
      if (response.status !== 200) {
        return
      }

      const exportData = response.data as unknown as ExportDataResponse
      checkExportFetcher(exportData.uid, exportData.status)

      setRows((currentRows) => {
        const newRows = [...currentRows]
        const existingIndex = newRows.findIndex((rowData) => rowData.uid === exportData.uid)

        if (existingIndex >= 0) {
          newRows[existingIndex] = exportData
        } else {
          newRows.unshift(exportData)
        }

        return newRows
      })
    } catch {
      // A temporary network error should not kill polling.
    }
  }

  function deleteExport(exportUid: string) {
    openDeleteExportModal(async () => {
      setDeletingExports((prev) => new Set(prev).add(exportUid))
      try {
        await deleteExportMutation.mutateAsync({ uidAsset: props.asset.uid, uidExport: exportUid })
      } catch {
        notify(t('Failed to delete export'), 'error')
      } finally {
        setDeletingExports((prev) => {
          const next = new Set(prev)
          next.delete(exportUid)
          return next
        })
      }
    })
  }

  useEffect(
    () => () => {
      stopAllExportFetchers()
    },
    [props.asset.uid],
  )

  useEffect(() => {
    if (exportsListQuery.isSuccess && exportsListQuery.data.status === 200) {
      const exportRows = exportsListQuery.data.data.results as unknown as ExportDataResponse[]

      // Stop fetchers for exports that are no longer in the list
      const currentExportUids = new Set(exportRows.map((row) => row.uid))
      for (const fetcherUid of exportFetchersRef.current.keys()) {
        if (!currentExportUids.has(fetcherUid)) {
          stopExportFetcher(fetcherUid)
        }
      }

      // Start/check fetchers for exports in the list
      exportRows.forEach((exportData) => {
        checkExportFetcher(exportData.uid, exportData.status)
      })

      setRows(exportRows)
      setIsComponentReady(true)
    }
  }, [exportsListQuery.data, exportsListQuery.isSuccess])

  useEffect(() => {
    if (exportsListQuery.isError) {
      setRows([])
      setIsComponentReady(true)
    }
  }, [exportsListQuery.isError])

  /**
   * For `true` it is "Yes", any other (e.g. `false` or missing) is "No"
   */
  function renderBooleanAnswer(isTrue: boolean) {
    if (isTrue) {
      return t('Yes')
    } else {
      return t('No')
    }
  }

  /**
   * Unchecked wisdom copied from old version of this component:
   * > Some old SPSS exports may have a meaningless `lang` attribute -- disregard it
   */
  function renderLanguage(exportLang: ExportDataLang) {
    const exportLangCast = exportLang as keyof typeof EXPORT_FORMATS
    // Unknown happens when export was done for a translated language that
    // doesn't exist in current form version
    let languageDisplay: React.ReactNode = <em>{t('Unknown')}</em>
    const langIndex = getLanguageIndex(props.asset, exportLangCast)
    if (EXPORT_FORMATS[exportLangCast]) {
      // Regardless if there is a translation or not, the export has a label that we can display to the user
      languageDisplay = EXPORT_FORMATS[exportLangCast].label
    } else {
      languageDisplay = exportLangCast
    }
    return languageDisplay
  }

  const canDeleteExports = userCan(PERMISSIONS_CODENAMES.view_submissions, props.asset)

  function getRows() {
    return rows.map((exportData) => {
      const exportType = exportData.data.type
      const matchingExportSetting = findMatchingExportSettingForExport(exportData, exportSettings)

      return [
        EXPORT_TYPES[exportType]?.label || t('Unknown format'),
        formatTime(exportData.date_created),
        renderLanguage(exportData.data.lang),
        <Text key='include-groups' ta='center'>
          {renderBooleanAnswer(exportData.data.hierarchy_in_labels)}
        </Text>,
        <Text key='multiple-versions' ta='center'>
          {renderBooleanAnswer(exportData.data.fields_from_all_versions)}
        </Text>,
        <Flex gap='xs' justify='flex-end' align='center' direction='row' wrap='nowrap' key='buttons'>
          {exportData.status === ExportStatusName.complete && (
            <Button
              type='secondary'
              size='m'
              startIcon='download'
              label={t('Download')}
              onClick={() => {
                if (exportData.result !== null) {
                  window.open(exportData.result, '_blank')
                }
              }}
            />
          )}

          {/*
            Sync links regenerate the export on every request, so they can be
            pasted straight into Excel / Power BI / Google Sheets as a live
            data source. Only shown when this export can be traced back to a
            saved export setting, since that is what the URL belongs to.
            XLSX is surfaced directly as the common case; CSV lives in the menu.
          */}
          {matchingExportSetting && (
            <Button
              type='secondary'
              size='m'
              startIcon='link'
              label={t('XLSX')}
              tooltip={t('Copy synchronous XLSX link')}
              onClick={() => copySyncLink(matchingExportSetting.data_url_xlsx, 'XLSX')}
            />
          )}

          {exportData.status === ExportStatusName.error && (
            <span className='right-tooltip' data-tip={exportData.messages?.error}>
              {t('Export Failed')}
            </span>
          )}

          {exportData.status !== ExportStatusName.complete && exportData.status !== ExportStatusName.error && (
            <span className='animate-processing'>{t('Processing…')}</span>
          )}

          {(matchingExportSetting || canDeleteExports) && (
            <Menu closeOnItemClick position='bottom-end' offset={2}>
              <Menu.Target>
                <ActionIcon size='md' variant='transparent' iconName='more' tooltip={t('More actions')} />
              </Menu.Target>

              <Menu.Dropdown>
                {matchingExportSetting && (
                  <Menu.Item
                    leftSection={<Icon name='link' size='s' />}
                    onClick={() => copySyncLink(matchingExportSetting.data_url_csv, 'CSV')}
                  >
                    {t('Copy synchronous CSV link')}
                  </Menu.Item>
                )}

                {canDeleteExports && (
                  <Menu.Item
                    color='red'
                    leftSection={<Icon name='trash' size='s' />}
                    disabled={deletingExports.has(exportData.uid)}
                    onClick={() => deleteExport(exportData.uid)}
                  >
                    {t('Delete')}
                  </Menu.Item>
                )}
              </Menu.Dropdown>
            </Menu>
          )}
        </Flex>,
      ]
    })
  }

  if (!isComponentReady) {
    return (
      <bem.FormView__row>
        <bem.FormView__cell>
          <LoadingSpinner />
        </bem.FormView__cell>
      </bem.FormView__row>
    )
  }

  if (rows.length === 0 || props.selectedExportType.isLegacy) {
    return null
  }

  return (
    <React.Fragment>
      <bem.FormView__cell m={['page-subtitle']}>
        <Flex gap='sm' align='baseline' wrap='wrap'>
          {t('Exports')}
          {envStore.isReady && envStore.data.support_url && (
            <Text
              component='a'
              size='sm'
              fw='normal'
              href={envStore.data.support_url + SYNCHRONOUS_EXPORTS_SUPPORT_URL}
              target='_blank'
              rel='noreferrer'
            >
              {t('About synchronous export links')}
            </Text>
          )}
        </Flex>
      </bem.FormView__cell>

      <SimpleTable
        head={[
          t('Type'),
          t('Created'),
          t('Language'),
          <Text key='include-groups' ta='center'>
            {t('Include Groups')}
          </Text>,
          <Text key='multiple-versions' ta='center'>
            {t('Multiple Versions')}
          </Text>,
          '',
        ]}
        body={getRows()}
        minWidth={600}
      />
    </React.Fragment>
  )
}
