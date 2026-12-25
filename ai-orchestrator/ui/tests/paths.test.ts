import { test } from 'node:test'
import assert from 'node:assert/strict'
import { folderName } from '../src/paths.ts'

test('folder name on macOS, Linux and Windows', () => {
  assert.equal(folderName('/Users/x/Projem'), 'Projem')
  assert.equal(folderName('C:\\Users\\x\\Projem'), 'Projem')
  assert.equal(folderName('C:\\Projem\\'), 'Projem')
  assert.equal(folderName('/'), '/')
})
