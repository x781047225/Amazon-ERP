import test from 'node:test'
import assert from 'node:assert/strict'
import {normalizeImages} from '../src/mobileApi.js'

test('advertising image fields use the same image proxy as product images',()=>{
 const source='http://m.media-amazon.com/images/I/test.jpg'
 const rows=normalizeImages([{image:source,image_url:source},{image:'/api/products/images/test.webp'}])
 const expected='/api/mobile/image?url='+encodeURIComponent(source.replace('http:','https:'))
 assert.deepEqual(rows,[{image:expected,image_url:expected},{image:'/api/products/images/test.webp'}])
})

test('only compatible Amazon image URLs are sent to the image proxy',()=>{
 const sources=['https://example.test/images/I/test.jpg','https://m.media-amazon.com/other/test.jpg','https://account@m.media-amazon.com/images/I/test.jpg']
 assert.deepEqual(normalizeImages(sources.map(image=>({image}))),sources.map(image=>({image})))
})
